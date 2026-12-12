"""风险分级与确认强度策略（REQ-AGT-06、REQ-AGT-08、REQ-AGT-14）。

原则：**fail-closed**。未知风险等级按 ``capital`` 处理；``confirmation`` 不得低于
风险等级要求（不允许把 capital 的确认强度降成 single）。
"""
from __future__ import annotations

from .models import RISK_LEVELS

__all__ = [
    "REQUIRED_CONFIRMATION",
    "CONFIRMATION_STRENGTH",
    "RiskPolicyError",
    "normalize_risk_level",
    "required_confirmation",
    "validate_confirmation",
]


class RiskPolicyError(ValueError):
    """风险等级或确认强度不满足策略。"""


# 风险等级 -> 最低确认强度
REQUIRED_CONFIRMATION: dict[str, str] = {
    "read": "none",
    "reversible_write": "single",
    "irreversible_write": "strong",
    "capital": "dual_sign",
}

# 确认强度序（数值越大越严格）
CONFIRMATION_STRENGTH: dict[str, int] = {
    "none": 0,
    "single": 1,
    "strong": 2,
    "dual_sign": 3,
}


def normalize_risk_level(value: str | None) -> str:
    """把任意/缺失的等级收敛为合法等级；未知一律降级为 ``capital``。"""
    text = (value or "").strip().lower()
    if text in RISK_LEVELS:
        return text
    return "capital"


def required_confirmation(risk_level: str) -> str:
    return REQUIRED_CONFIRMATION[normalize_risk_level(risk_level)]


def validate_confirmation(risk_level: str, confirmation: str) -> str:
    """校验确认强度不低于风险要求，返回规范化后的确认值。

    Raises:
        RiskPolicyError: 确认强度偏低或非法。
    """
    risk = normalize_risk_level(risk_level)
    required = REQUIRED_CONFIRMATION[risk]
    actual = (confirmation or "").strip().lower()
    if actual not in CONFIRMATION_STRENGTH:
        raise RiskPolicyError(f"非法确认强度：{confirmation!r}")
    if CONFIRMATION_STRENGTH[actual] < CONFIRMATION_STRENGTH[required]:
        raise RiskPolicyError(
            f"确认强度不足：风险 {risk} 至少需要 {required}，实际 {actual}"
        )
    return actual
