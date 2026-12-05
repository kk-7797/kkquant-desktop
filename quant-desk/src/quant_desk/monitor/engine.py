"""巡检引擎：交易时段判断 + 定时巡检 + 数据采集 + 告警推送（方案 4.1.2/4.1.3）。

引擎按交易时段每 30s 巡检一次，采集 MarketSnapshot，调 RuleEngine 评估，
把触发的告警写入 advice 台账的 alert 表并推送到事件流。
非交易时段只保留 system_degraded 检查。
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..advice import AdviceService, AlertCreate
from .rules import AlertTrigger, MarketSnapshot, RuleEngine

logger = logging.getLogger(__name__)

__all__ = ["MonitorEngine", "RiskScoreCache", "is_trading_hours", "is_weekday"]

# A 股交易时段（24h 制）
_MORNING_START = (9, 30)
_MORNING_END = (11, 30)
_AFTERNOON_START = (13, 0)
_AFTERNOON_END = (15, 0)

# 巡检间隔
TICK_INTERVAL_SECS = 30

# AI 风险分刷新间隔（秒）。风险分基于日线，盘中 30s 刷一次没有信息增量，
# 却要为每个标的拉一次 K 线——因此单独给一个慢得多的节奏。
RISK_REFRESH_SECS = 300


def is_weekday(dt: datetime | None = None) -> bool:
    dt = dt or datetime.now()
    return dt.weekday() < 5


def is_trading_hours(dt: datetime | None = None) -> bool:
    """当前是否在 A 股交易时段内。"""
    dt = dt or datetime.now()
    if not is_weekday(dt):
        return False
    t = (dt.hour, dt.minute)
    return (_MORNING_START <= t < _MORNING_END
            or _AFTERNOON_START <= t < _AFTERNOON_END)


class RiskScoreCache:
    """AI 大跌风险分缓存：按 ``interval`` 节流，单标的失败不影响其余标的。

    放在独立类里复用：inproc 模式由 ``MonitorEngine`` 持有一份，http 模式由客户端
    侧的巡检代理持有一份（风险模型依赖行情客户端，不能跟着规则搬进内核）。
    """

    def __init__(self, interval: float = RISK_REFRESH_SECS,
                 max_symbols: int = 20) -> None:
        self.interval = interval
        self.max_symbols = max_symbols
        self._cache: dict[str, dict[str, Any]] = {}
        self._ts = 0.0

    async def refresh(self, provider: Callable[[str], Any] | None,
                      symbols: list[str]) -> dict[str, dict[str, Any]]:
        """刷新并返回风险分；provider 未设置或全部失败时沿用上次结果。"""
        if provider is None or not symbols:
            return self._cache
        now = time.time()
        if self._cache and now - self._ts < self.interval:
            return self._cache
        cache: dict[str, dict[str, Any]] = {}
        for sym in symbols[: self.max_symbols]:
            try:
                info = await provider(sym)
            except Exception as exc:  # noqa: BLE001
                logger.debug("AI 风险分获取失败 %s：%s", sym, exc)
                continue
            if not info or info.get("risk_level") is None:
                continue
            cache[sym] = {
                "prob": float(info.get("risk_prob", 0.0)),
                "level": int(info.get("risk_level", 0)),
                "label": str(info.get("risk_label", "")),
                "horizon": int(info.get("risk_horizon", 10)),
                "thr": float(info.get("risk_thr", 0.05)),
            }
        if cache:
            self._cache = cache
            self._ts = now
            logger.info("AI 风险分已刷新：%d 个标的（%s）", len(cache),
                        ", ".join(f"{k}:L{v['level']}" for k, v in list(cache.items())[:5]))
        return self._cache


class MonitorEngine:
    """巡检引擎。

    依赖注入的 service 在采集时可能不可用（行情离线、受控端离线），
    引擎容错处理——采集失败只影响对应数据字段，不中断巡检。
    """

    def __init__(self, rule_engine: RuleEngine, advice: AdviceService,
                 event_pusher: Callable[[dict[str, Any]], Any] | None = None,
                 tick_interval: int = TICK_INTERVAL_SECS,
                 risk_interval: int = RISK_REFRESH_SECS,
                 max_risk_symbols: int = 20) -> None:
        self.rules = rule_engine
        self.advice = advice
        self.event_pusher = event_pusher
        # AI 风险分刷新间隔：拉 K 线 + 推理较重，没必要跟着 30s 巡检走
        self.risk_interval = risk_interval
        self.max_risk_symbols = max_risk_symbols
        self._risk_provider: Callable[[str], Any] | None = None
        self._risks = RiskScoreCache(risk_interval, max_risk_symbols)
        self.tick_interval = tick_interval
        self._task: asyncio.Task | None = None
        # 采集回调（由外部设置，解耦具体 service 依赖）
        self._snapshot_collector: Callable[[], Any] | None = None

    def set_collector(self, collector: Callable[[], Any]) -> None:
        """设置 snapshot 采集回调：``async () -> MarketSnapshot``。"""
        self._snapshot_collector = collector

    async def collect_snapshot(self) -> MarketSnapshot:
        """采集一次 MarketSnapshot。collector 未设置时返回空 snapshot。"""
        if self._snapshot_collector is None:
            return MarketSnapshot()
        try:
            return await self._snapshot_collector()
        except Exception as exc:
            logger.warning("采集行情快照失败：%s", exc)
            return MarketSnapshot(market_online=False, trader_online=False)

    def set_risk_provider(self, provider: Callable[[str], Any] | None) -> None:
        """设置 AI 风险分提供者：``async (symbol) -> dict | None``。

        symbol 形如 ``USHA600000``。返回的字典需含 ``risk_prob / risk_level /
        risk_label / risk_horizon / risk_thr``（即 AIEngine.predict 的输出子集）。
        未设置或返回 None 时，``ai_risk_high`` 规则静默不触发。
        """
        self._risk_provider = provider

    async def _refresh_ai_risks(self, symbols: list[str]) -> dict[str, dict[str, Any]]:
        """刷新并返回 AI 风险分；失败不影响巡检其余部分。"""
        return await self._risks.refresh(self._risk_provider, symbols)

    async def tick(self) -> list[AlertTrigger]:
        """一次巡检：采集 → 评估 → 写库 → 推送。返回触发的告警。"""
        snap = await self.collect_snapshot()
        # 把 AI 风险分注入快照，供 ai_risk_high 规则评估
        if snap.quotes:
            snap.ai_risks = await self._refresh_ai_risks(list(snap.quotes.keys()))
        triggers = self.rules.evaluate(snap)
        for trigger in triggers:
            await self._persist_and_push(trigger)
        return triggers

    async def evaluate_and_persist(self, snap: MarketSnapshot,
                                   types: tuple[str, ...] | None = None
                                   ) -> list[dict[str, Any]]:
        """评估给定快照并落库，返回每条告警的推送载荷。

        与 ``tick`` 的分工：采集、AI 风险分、事件推送由调用方负责（http 模式下
        这些依赖客户端进程），这里只做纯评估 + 写台账。
        """
        payloads: list[dict[str, Any]] = []
        for trigger in self.rules.evaluate(snap, types=types):
            payload = await self._persist_and_push(trigger)
            if payload is not None:
                payloads.append(payload)
        return payloads

    async def _persist_and_push(self, trigger: AlertTrigger) -> dict[str, Any] | None:
        try:
            alert = await self.advice.create_alert(AlertCreate(
                rule_id=trigger.rule_id, symbol=trigger.symbol or None,
                level=trigger.level, trigger_value=trigger.trigger_value,
                message=trigger.message,
                delivered_channels=",".join(trigger.channels)))
        except Exception as exc:
            logger.warning("告警写入台账失败：%s", exc)
            return None
        payload = {
            "rule_id": trigger.rule_id,
            "symbol": trigger.symbol,
            "level": trigger.level,
            "message": trigger.message,
            "trigger_value": trigger.trigger_value,
            "channels": list(trigger.channels),
            "alert_id": alert.id,
            "triggered_at": alert.triggered_at,
        }
        if self.event_pusher is not None:
            try:
                self.event_pusher({
                    "type": "alert", "level": trigger.level,
                    "rule_id": trigger.rule_id, "symbol": trigger.symbol,
                    "message": trigger.message, "alert_id": alert.id,
                    "triggered_at": alert.triggered_at,
                })
            except Exception as exc:
                logger.debug("告警推送失败：%s", exc)
        return payload

    async def start(self) -> None:
        """启动定时巡检（后台 task）。"""
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._run_loop())
        logger.info("巡检引擎已启动，间隔 %ss", self.tick_interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(self.tick_interval)
                if is_trading_hours():
                    triggers = await self.tick()
                    if triggers:
                        logger.info("巡检触发 %d 条告警", len(triggers))
                else:
                    # 非交易时段只检查 system_degraded
                    await self._check_system_health()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("巡检循环异常：%s", exc)

    async def _check_system_health(self) -> None:
        """非交易时段的系统健康检查（只评估 system_degraded 类规则）。

        必须走 ``rules.evaluate`` 而不是直接 ``_evaluate_one``：掉线是持续状态，
        30s 巡检一次，绕过冷却与每日上限会在一夜之间写出上百条重复告警。
        """
        health_rules = [r for r in self.rules.get_all()
                        if r.enabled and r.type == "system_degraded"]
        if not health_rules:
            return
        snap = await self.collect_snapshot()
        triggers = self.rules.evaluate(snap, types=("system_degraded",))
        for trigger in triggers:
            await self._persist_and_push(trigger)
