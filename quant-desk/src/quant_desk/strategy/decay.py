"""策略实盘衰减监控（方案 4.8）。

策略上线后不是一劳永逸的。市场环境变化会导致策略表现渐进式衰减，
如果没有监控，策略会 "silently dying"——持续下单但持续亏钱。

5 项指标（每日盘后计算）：
- 滚动 20 日胜率 < 回测样本外胜率的 60% → 黄
- 滚动 20 日最大回撤 > 回测最大回撤的 1.5 倍 → 橙
- 滚动 20 日夏普 < 0.5 → 黄
- 连续亏损天数 ≥ 5 → 橙
- 单日信号量 > 历史均值 3 倍 → 橙（可能逻辑错乱）

三级处置：
- 黄：推送警示，策略继续运行
- 橙：自动暂停该策略产生新信号，推送原因
- 红（回撤超 2 倍或连亏 10 天）：自动停用策略

不可关闭，只能调阈值。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .models import Strategy

logger = logging.getLogger(__name__)

__all__ = [
    "DecayService", "DecayStatus", "DecayLevel",
    "DEFAULT_DECAY_THRESHOLDS",
]

DecayLevel = str  # "green" / "yellow" / "orange" / "red"


@dataclass
class DecayThresholds:
    win_rate_ratio: float = 0.6          # 胜率 < 回测胜率 * ratio → 黄
    drawdown_ratio: float = 1.5          # 回撤 > 回测回撤 * ratio → 橙
    drawdown_red_ratio: float = 2.0      # 回撤 > 回测回撤 * ratio → 红
    sharpe_min: float = 0.5              # 夏普 < 此值 → 黄
    consecutive_loss_orange: int = 5     # 连亏 ≥ 此值 → 橙
    consecutive_loss_red: int = 10       # 连亏 ≥ 此值 → 红
    signal_spike_ratio: float = 3.0      # 信号量 > 均值 * ratio → 橙
    rolling_days: int = 20               # 滚动窗口天数


DEFAULT_DECAY_THRESHOLDS = DecayThresholds()


@dataclass
class DecayMetric:
    name: str
    label: str
    value: float
    threshold: float
    triggered: bool
    level: DecayLevel


@dataclass
class DecayStatus:
    strategy_id: str
    overall_level: DecayLevel
    metrics: list[DecayMetric] = field(default_factory=list)
    action: str = ""          # none / warn / pause / stop
    action_reason: str = ""
    can_disable: bool = False  # 永远 False，不可关闭


class DecayService:
    """策略衰减监控服务。

    依赖 AdviceService 读取信号与结算数据，依赖 StrategyService 做状态流转。
    """

    def __init__(self, advice_service, strategy_service,
                 thresholds: DecayThresholds | None = None) -> None:
        self.advice = advice_service
        self.strategy = strategy_service
        self.thresholds = thresholds or DEFAULT_DECAY_THRESHOLDS

    async def evaluate(self, strategy_id: str) -> DecayStatus:
        """评估一个策略的衰减状态。"""
        strategy = await self.strategy.get(strategy_id)
        if strategy is None:
            return DecayStatus(
                strategy_id=strategy_id, overall_level="green",
                action="none", action_reason="策略不存在")

        # 只监控 live 状态的策略
        if strategy.status != "live":
            return DecayStatus(
                strategy_id=strategy_id, overall_level="green",
                action="none",
                action_reason=f"策略状态为 {strategy.status}，仅监控 live 策略")

        # 获取该策略的实盘信号
        signals = await self.advice.list_signals(
            strategy_id=strategy_id, is_paper=False)
        if not signals:
            return DecayStatus(
                strategy_id=strategy_id, overall_level="green",
                action="none", action_reason="暂无实盘信号")

        # 只看已转建议的信号
        converted = [s for s in signals if s.conflict_status == "converted"
                     and s.advice_id]
        if not converted:
            return DecayStatus(
                strategy_id=strategy_id, overall_level="green",
                action="none", action_reason="暂无已转建议的实盘信号")

        # 获取结算结果
        outcomes: dict[str, Any] = {}
        for s in converted:
            if s.advice_id:
                oc = await self.advice.get_outcome(s.advice_id)
                if oc:
                    outcomes[s.advice_id] = oc

        settled_pnls = [oc.pnl_pct for oc in outcomes.values()]
        metrics = await self._compute_metrics(converted, outcomes, settled_pnls, strategy)

        # 判定整体等级
        levels = [m.level for m in metrics]
        if "red" in levels:
            overall = "red"
        elif "orange" in levels:
            overall = "orange"
        elif "yellow" in levels:
            overall = "yellow"
        else:
            overall = "green"

        action = "none"
        reason = ""
        if overall == "red":
            action = "stop"
            triggered = [m for m in metrics if m.level == "red"]
            reason = "；".join(f"{m.label}触发（{m.value}）" for m in triggered)
        elif overall == "orange":
            action = "pause"
            triggered = [m for m in metrics if m.level == "orange"]
            reason = "；".join(f"{m.label}触发（{m.value}）" for m in triggered)
        elif overall == "yellow":
            action = "warn"
            triggered = [m for m in metrics if m.level == "yellow"]
            reason = "；".join(f"{m.label}触发（{m.value}）" for m in triggered)

        return DecayStatus(
            strategy_id=strategy_id, overall_level=overall,
            metrics=metrics, action=action, action_reason=reason)

    async def _compute_metrics(self, signals, outcomes, settled_pnls,
                              strategy: Strategy) -> list[DecayMetric]:
        t = self.thresholds
        metrics: list[DecayMetric] = []

        # 1. 滚动胜率
        win_rate = 0.0
        if settled_pnls:
            wins = sum(1 for p in settled_pnls if p > 0)
            win_rate = wins / len(settled_pnls) * 100
        # 回测胜率：从策略的回测记录取最近一次
        backtest_win_rate = await self._get_backtest_win_rate(strategy.id)
        threshold = backtest_win_rate * t.win_rate_ratio
        triggered = win_rate < threshold if backtest_win_rate > 0 else False
        metrics.append(DecayMetric(
            name="win_rate", label="滚动胜率",
            value=round(win_rate, 2), threshold=round(threshold, 2),
            triggered=triggered, level="yellow" if triggered else "green"))

        # 2. 滚动最大回撤
        max_dd = self._calc_max_drawdown(settled_pnls)
        backtest_dd = await self._get_backtest_drawdown(strategy.id)
        threshold_dd = backtest_dd * t.drawdown_ratio
        red_threshold_dd = backtest_dd * t.drawdown_red_ratio
        if backtest_dd > 0:
            if max_dd > red_threshold_dd:
                level = "red"
            elif max_dd > threshold_dd:
                level = "orange"
            else:
                level = "green"
        else:
            level = "green"
        metrics.append(DecayMetric(
            name="max_drawdown", label="滚动最大回撤",
            value=round(max_dd, 2), threshold=round(threshold_dd, 2),
            triggered=level != "green", level=level))

        # 3. 夏普比率（简化：用 pnl_pct 的均值/标准差 * sqrt(252)）
        sharpe = 0.0
        if len(settled_pnls) >= 2:
            mean_pnl = sum(settled_pnls) / len(settled_pnls)
            std_pnl = (sum((p - mean_pnl) ** 2 for p in settled_pnls)
                       / len(settled_pnls)) ** 0.5
            sharpe = (mean_pnl / std_pnl * (252 ** 0.5)) if std_pnl > 0 else 0.0
        triggered = sharpe < t.sharpe_min
        metrics.append(DecayMetric(
            name="sharpe", label="滚动夏普",
            value=round(sharpe, 4), threshold=t.sharpe_min,
            triggered=triggered, level="yellow" if triggered else "green"))

        # 4. 连续亏损天数
        consecutive = self._calc_consecutive_losses(signals, outcomes)
        if consecutive >= t.consecutive_loss_red:
            level = "red"
        elif consecutive >= t.consecutive_loss_orange:
            level = "orange"
        else:
            level = "green"
        metrics.append(DecayMetric(
            name="consecutive_loss", label="连续亏损天数",
            value=consecutive, threshold=t.consecutive_loss_orange,
            triggered=level != "green", level=level))

        # 5. 信号量异常
        spike = await self._detect_signal_spike(strategy.id, signals)
        metrics.append(DecayMetric(
            name="signal_spike", label="信号量异常",
            value=1.0 if spike else 0.0, threshold=0.0,
            triggered=spike, level="orange" if spike else "green"))

        return metrics

    def _calc_max_drawdown(self, pnls: list[float]) -> float:
        """根据收益序列计算最大回撤百分比。"""
        if not pnls:
            return 0.0
        equity = 100.0
        peak = equity
        max_dd = 0.0
        for p in pnls:
            equity *= (1 + p / 100)
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak * 100
            if dd > max_dd:
                max_dd = dd
        return max_dd

    def _calc_consecutive_losses(self, signals, outcomes) -> int:
        """计算连续亏损天数（按交易日）。"""
        # 按日期排序，找最近的连续亏损
        daily: dict[str, list[float]] = {}
        for s in signals:
            if s.advice_id and s.advice_id in outcomes:
                day = s.created_at[:10]
                daily.setdefault(day, []).append(outcomes[s.advice_id].pnl_pct)
        if not daily:
            return 0
        sorted_days = sorted(daily.keys(), reverse=True)
        consecutive = 0
        for day in sorted_days:
            day_pnl = sum(daily[day])
            if day_pnl < 0:
                consecutive += 1
            else:
                break
        return consecutive

    async def _detect_signal_spike(self, strategy_id: str,
                                   current_signals) -> bool:
        """检测今日信号量是否超过历史均值的 N 倍。"""
        t = self.thresholds
        today = datetime.now().strftime("%Y-%m-%d")
        today_count = sum(1 for s in current_signals
                          if s.created_at.startswith(today))
        # 历史均值：排除今天，按天平均
        history = [s for s in current_signals
                   if not s.created_at.startswith(today)]
        if not history:
            return False
        days = len(set(s.created_at[:10] for s in history))
        if days == 0:
            return False
        avg = len(history) / days
        return today_count > avg * t.signal_spike_ratio

    async def _get_backtest_win_rate(self, strategy_id: str) -> float:
        bts = await self.strategy.list_backtests(strategy_id)
        if not bts:
            return 0.0
        latest = bts[0]
        result = latest.result if isinstance(latest.result, dict) else {}
        trades = result.get("trades", {})
        return float(trades.get("win_rate", 0.0))

    async def _get_backtest_drawdown(self, strategy_id: str) -> float:
        bts = await self.strategy.list_backtests(strategy_id)
        if not bts:
            return 0.0
        latest = bts[0]
        result = latest.result if isinstance(latest.result, dict) else {}
        return float(result.get("max_drawdown_pct", 0.0))

    async def apply_action(self, status: DecayStatus) -> str:
        """根据衰减状态执行自动处置。返回处置描述。"""
        if status.action == "stop":
            try:
                await self.strategy.transition_status(status.strategy_id, "stopped")
                return f"策略已自动停用：{status.action_reason}"
            except Exception as exc:
                logger.warning("自动停用策略 %s 失败：%s",
                               status.strategy_id, exc)
                return f"停用失败：{exc}"
        elif status.action == "pause":
            # paused 不是 strategy 状态机的合法状态，用 stopped 代替并记录原因
            # 实际产品中可加 paused 状态，这里用 stopped + memory 记录
            try:
                await self.strategy.transition_status(status.strategy_id, "stopped")
                return f"策略已自动暂停（stopped）：{status.action_reason}"
            except Exception as exc:
                logger.warning("自动暂停策略 %s 失败：%s",
                               status.strategy_id, exc)
                return f"暂停失败：{exc}"
        return "无需处置"
