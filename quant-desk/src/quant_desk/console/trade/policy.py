"""确认分级与语音/文本同权（REQ-AGT-25、REQ-AGT-14）。

语音与文本进入同一权限与会话模型；语音不得因"不便"降级确认强度。
``capital`` 一律要求确认 + 双签。
"""
from __future__ import annotations

from dataclasses import dataclass

from ...catalog.risk import normalize_risk_level, required_confirmation

__all__ = ["PolicyDecision", "ConfirmationPolicy"]


@dataclass
class PolicyDecision:
    risk_level: str
    strength: str
    requires_confirmation: bool
    requires_dual_sign: bool
    channel: str
    same_as_text: bool = True


class ConfirmationPolicy:
    def evaluate(self, risk_level: str, channel: str = "text") -> PolicyDecision:
        risk = normalize_risk_level(risk_level)
        strength = required_confirmation(risk)
        return PolicyDecision(
            risk_level=risk,
            strength=strength,
            requires_confirmation=strength != "none",
            requires_dual_sign=risk == "capital",
            channel=channel,
            same_as_text=True,
        )

    def assert_same_rights(self, risk_level: str) -> bool:
        text = self.evaluate(risk_level, "text")
        voice = self.evaluate(risk_level, "voice")
        return (text.strength == voice.strength
                and text.requires_dual_sign == voice.requires_dual_sign)
