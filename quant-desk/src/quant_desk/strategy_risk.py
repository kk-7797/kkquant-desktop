"""策略级风控（方案 4.5.5）。

独立于账户级闸门，在信号产生时生效。
- 单策略日内额度：单个策略一天最多产生多少金额的信号
- 单策略最大持仓：最多持有几只标的、占总资产比例
- 策略冷却期：连续 N 次止损后自动暂停 M 天
- 信号频率上限：每日最多产生 K 个信号
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

__all__ = ["StrategyRiskGate", "StrategyRiskConfig", "SignalCheckResult"]


@dataclass
class StrategyRiskConfig:
    max_daily_value: float = 0.0       # 单策略日内额度，0=不限
    max_positions: int = 0             # 单策略最大持仓数，0=不限
    max_position_pct: float = 0.30     # 单策略占总资产比例上限
    signal_cooldown_secs: int = 0      # 连续止损后冷却秒数
    stop_loss_threshold: int = 3       # 连续止损次数阈值
    max_signals_per_day: int = 0       # 每日信号频率上限，0=不限


@dataclass
class SignalCheckResult:
    ok: bool
    reason: str = ""


@dataclass
class StrategyRiskGate:
    """策略级风控闸门。每个策略一个实例。"""
    config: StrategyRiskConfig
    _daily_value: float = 0.0
    _daily_signals: int = 0
    _current_date: str = ""
    _consecutive_stops: int = 0
    _cooldown_until: float = 0.0
    _positions: set[str] = field(default_factory=set)

    def _roll_day(self) -> None:
        """跨日归零日内累计。必须在读写两侧都调用——只在 check 里归零会让
        「先 record 再 check」的调用顺序把当天已用额度清成 0，额度上限失效。"""
        today = time.strftime("%Y-%m-%d")
        if today != self._current_date:
            self._current_date = today
            self._daily_value = 0.0
            self._daily_signals = 0

    def check_signal(self, symbol: str, value: float,
                     total_asset: float) -> SignalCheckResult:
        now = time.time()
        self._roll_day()

        if now < self._cooldown_until:
            remaining = int(self._cooldown_until - now)
            return SignalCheckResult(False, f"策略冷却中，还需 {remaining} 秒")

        cfg = self.config
        if cfg.max_daily_value > 0 and self._daily_value + value > cfg.max_daily_value:
            return SignalCheckResult(False, f"日内额度将超限：{self._daily_value + value:.0f} > {cfg.max_daily_value}")

        if cfg.max_signals_per_day > 0 and self._daily_signals >= cfg.max_signals_per_day:
            return SignalCheckResult(False, f"每日信号上限：{self._daily_signals} >= {cfg.max_signals_per_day}")

        if cfg.max_positions > 0 and symbol not in self._positions and len(self._positions) >= cfg.max_positions:
            return SignalCheckResult(False, f"持仓数上限：{len(self._positions)} >= {cfg.max_positions}")

        if (
            total_asset > 0
            and cfg.max_position_pct > 0
            and value / total_asset > cfg.max_position_pct
        ):
            return SignalCheckResult(False, f"单笔占比 {value/total_asset*100:.1f}% > {cfg.max_position_pct*100:.0f}%")

        return SignalCheckResult(True)

    def record_signal(self, symbol: str, value: float) -> None:
        self._roll_day()
        self._daily_value += value
        self._daily_signals += 1
        self._positions.add(symbol)

    def record_stop_loss(self) -> None:
        self._consecutive_stops += 1
        if self._consecutive_stops >= self.config.stop_loss_threshold:
            self._cooldown_until = time.time() + self.config.signal_cooldown_secs
            self._consecutive_stops = 0

    def record_win(self) -> None:
        self._consecutive_stops = 0

    def remove_position(self, symbol: str) -> None:
        self._positions.discard(symbol)

    def status(self) -> dict[str, Any]:
        return {
            "daily_value": self._daily_value,
            "daily_signals": self._daily_signals,
            "positions": len(self._positions),
            "consecutive_stops": self._consecutive_stops,
            "cooling_down": time.time() < self._cooldown_until,
        }

    # --- 持久化 -------------------------------------------------------------

    def to_state(self) -> dict[str, Any]:
        """导出可 JSON 化的状态，供 run 重启后恢复日内额度/冷却期。"""
        return {
            "daily_value": self._daily_value,
            "daily_signals": self._daily_signals,
            "current_date": self._current_date,
            "consecutive_stops": self._consecutive_stops,
            "cooldown_until": self._cooldown_until,
            "positions": sorted(self._positions),
        }

    def restore_state(self, state: dict[str, Any] | None) -> None:
        if not isinstance(state, dict):
            return
        self._daily_value = _as_float(state.get("daily_value"))
        self._daily_signals = _as_int(state.get("daily_signals"))
        self._current_date = str(state.get("current_date") or "")
        self._consecutive_stops = _as_int(state.get("consecutive_stops"))
        self._cooldown_until = _as_float(state.get("cooldown_until"))
        positions = state.get("positions")
        if isinstance(positions, list):
            self._positions = {str(item) for item in positions if item}


def _as_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
