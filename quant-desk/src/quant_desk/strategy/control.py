"""本机策略远程启停控制（路径 B / T12）。

规则见 docs/09-量化/移动端定位定稿-20261111.md §4.1：
- STOP 只允许 live / simulating / verified，记 status_before_stop + version_before_stop；
- START 只允许 stopped，恢复到停前状态；回 live 需信任 ≥ L3、风控未封、版本未变，
  否则降级到 simulating 并返回 degraded=true；
- 同策略 10 秒内只允许一次控制；同 idempotencyKey 直接返回首次结果。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .store import StrategyStore

__all__ = [
    "ControlCommand", "StrategyControlError", "StrategyControlService",
]

STOPPABLE = ("live", "simulating", "verified")
RESUMABLE = ("live", "simulating", "verified")
_LEVEL_RANK = {"L1": 1, "L2": 2, "L3": 3, "L4": 4}


class StrategyControlError(Exception):
    """控制被拒；``code`` 直接作为接口错误码返回。"""

    def __init__(self, code: str, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class ControlCommand:
    action: str
    idempotency_key: str
    source: str = "REMOTE_MOBILE"
    device_id: str | None = None


class StrategyControlService:
    def __init__(self, store: StrategyStore, *,
                 idempotency_seconds: float = 10.0,
                 cooldown_seconds: float = 10.0) -> None:
        self.store = store
        self.idempotency_seconds = idempotency_seconds
        self.cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._last: dict[str, tuple[datetime, str]] = {}

    def control(self, strategy_id: str, cmd: ControlCommand, *,
                owner_scope: str, owner_id: str,
                trust_level: str = "L2", risk_blocked: bool = True) -> dict[str, Any]:
        if cmd.action not in ("start", "stop"):
            raise StrategyControlError("INVALID_REQUEST", "action 只能是 start/stop", 400)
        if not cmd.idempotency_key:
            raise StrategyControlError("INVALID_REQUEST", "缺少 idempotencyKey", 400)
        with self._lock:
            strategy = self.store.get(strategy_id)
            if strategy is None:
                raise StrategyControlError("NOT_FOUND", f"策略 {strategy_id} 不存在", 404)
            if self.store.get_owner(strategy_id) != (owner_scope, owner_id):
                raise StrategyControlError("OWNER_MISMATCH", "无权控制该策略", 403)

            cached = self.store.get_idempotent(
                cmd.idempotency_key, max_age_seconds=self.idempotency_seconds)
            if cached is not None:
                return cached

            self._check_cooldown(strategy_id, cmd.idempotency_key)

            if cmd.action == "stop":
                result = self._stop(strategy_id, strategy.status)
            else:
                result = self._start(strategy_id, strategy, trust_level, risk_blocked)

            self.store.save_idempotent(
                cmd.idempotency_key, strategy_id, cmd.action, result)
            self._last[strategy_id] = (datetime.now(), cmd.idempotency_key)
            return result

    def _check_cooldown(self, strategy_id: str, idem_key: str) -> None:
        last = self._last.get(strategy_id)
        if last is None:
            return
        elapsed = (datetime.now() - last[0]).total_seconds()
        if elapsed < self.cooldown_seconds and last[1] != idem_key:
            raise StrategyControlError(
                "IN_FLIGHT", "该策略刚被操作过，请 10 秒后再试", 429)

    def _stop(self, strategy_id: str, from_status: str) -> dict[str, Any]:
        if from_status not in STOPPABLE:
            raise StrategyControlError(
                "STRATEGY_STATE_INVALID",
                f"策略当前状态 {from_status} 不允许停止")
        strategy = self.store.get(strategy_id)
        assert strategy is not None
        if not self.store.record_stop(strategy_id, from_status, strategy.version):
            raise StrategyControlError(
                "STRATEGY_STATE_INVALID", "策略状态已变化，请刷新后重试")
        return {
            "strategyId": strategy_id,
            "from": from_status,
            "to": "stopped",
            "degraded": False,
            "asOf": _now(),
        }

    def _start(self, strategy_id: str, strategy: Any,
               trust_level: str, risk_blocked: bool) -> dict[str, Any]:
        if strategy.status != "stopped":
            raise StrategyControlError(
                "STRATEGY_STATE_INVALID",
                f"策略当前状态 {strategy.status} 不允许启动")

        degraded = False
        reason: str | None = None
        target = strategy.status_before_stop or "simulating"
        if target not in RESUMABLE:
            target, degraded, reason = "simulating", True, "PRECONDITION_FAILED"

        if target == "live":
            reasons: list[str] = []
            if _LEVEL_RANK.get(trust_level, 0) < _LEVEL_RANK["L3"]:
                reasons.append("TRUST_BELOW_LIVE")
            if risk_blocked:
                reasons.append("RISK_BLOCKED")
            if (strategy.version_before_stop is None
                    or strategy.version_before_stop != strategy.version):
                reasons.append("PRECONDITION_FAILED")
            if reasons:
                target, degraded, reason = "simulating", True, reasons[0]

        if not self.store.start_from_stopped(strategy_id, target):
            raise StrategyControlError(
                "STRATEGY_STATE_INVALID", "策略状态已变化，请刷新后重试")
        result: dict[str, Any] = {
            "strategyId": strategy_id,
            "from": "stopped",
            "to": target,
            "degraded": degraded,
            "asOf": _now(),
        }
        if reason:
            result["reason"] = reason
        return result


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
