"""实盘双开关与拒绝码透传（REQ-AGT-03）。

沿用既有鉴权（``X-KK-Local-Token`` / Bearer）与实盘双开关
``QD_KKTRADE_ALLOW_LIVE=1`` + ``KKTRADE_ALLOW_LIVE=1``。未满足时上游拒绝，
Agent 原样透出业务码与可读解释，不自动换账户/实例重试。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["LiveSwitchState", "LiveDecision", "LiveDisabled", "LiveGate",
           "LIVE_NOT_ENABLED", "AUTH_REQUIRED"]

LIVE_NOT_ENABLED = "LIVE_NOT_ENABLED"
AUTH_REQUIRED = "AUTH_REQUIRED"


@dataclass
class LiveSwitchState:
    qd_allow_live: bool = False
    kktrade_allow_live: bool = False
    token_present: bool = False

    @property
    def both_on(self) -> bool:
        return self.qd_allow_live and self.kktrade_allow_live and self.token_present


@dataclass
class LiveDecision:
    allowed: bool
    business_code: str = ""
    readable: str = ""


class LiveDisabled(PermissionError):
    def __init__(self, decision: LiveDecision) -> None:
        self.decision = decision
        self.business_code = decision.business_code
        super().__init__(decision.readable)


class LiveGate:
    def __init__(self, state: LiveSwitchState) -> None:
        self.state = state

    def check(self) -> LiveDecision:
        if self.state.both_on:
            return LiveDecision(allowed=True)
        if not self.state.token_present:
            return LiveDecision(False, AUTH_REQUIRED, "缺少实盘鉴权令牌，拒绝写单")
        return LiveDecision(
            False, LIVE_NOT_ENABLED,
            "实盘双开关未同时开启（QD_KKTRADE_ALLOW_LIVE 与 KKTRADE_ALLOW_LIVE）")

    def ensure(self) -> LiveDecision:
        decision = self.check()
        if not decision.allowed:
            raise LiveDisabled(decision)
        return decision

    @staticmethod
    def passthrough(business_code: str, message: str) -> dict[str, Any]:
        """原样透出上游业务码，不替换、不改写。"""
        return {"business_code": business_code, "message": message}
