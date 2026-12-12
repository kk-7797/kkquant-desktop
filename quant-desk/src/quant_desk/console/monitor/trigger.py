"""建议仅在用户主动询问时返回 + 告警/建议分离（REQ-AGT-21）。

- 非询问态零建议：``RecommendTrigger.gate`` 在非主动询问时返回空列表；
- 告警（Alert）与建议（Recommendation）结构分离，告警不含动作字段；
- 高危告警可按配置主动播报，但只播报警告、不含建议。
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from .recommend import Recommendation

__all__ = ["INQUIRY_PATTERNS", "Alert", "RecommendTrigger", "AlertPolicy", "separate"]

INQUIRY_PATTERNS = (
    "为什么", "怎么办", "有什么建议", "如何优化", "怎么优化", "怎么改进",
    "给点建议", "给个建议", "分析一下原因", "该怎么处理",
)


@dataclass
class Alert:
    alert_id: str
    metric: str
    severity: str            # info | warning | critical
    message: str
    at: float = field(default_factory=time.time)


class RecommendTrigger:
    @staticmethod
    def is_explicit_inquiry(text: str) -> bool:
        lowered = text or ""
        return any(pattern in lowered for pattern in INQUIRY_PATTERNS)

    def gate(self, text: str, recommendations: list[Recommendation]) -> list[Recommendation]:
        if self.is_explicit_inquiry(text):
            return recommendations
        return []


class AlertPolicy:
    def __init__(self, broadcast_high_risk: bool = False) -> None:
        self.broadcast_high_risk = broadcast_high_risk

    def should_broadcast(self, alert: Alert) -> bool:
        return self.broadcast_high_risk and alert.severity == "critical"

    @staticmethod
    def new_alert(metric: str, severity: str, message: str) -> Alert:
        return Alert(alert_id=f"alert-{uuid.uuid4().hex[:12]}", metric=metric,
                     severity=severity, message=message)


def separate(alerts: list[Alert],
             recommendations: list[Recommendation]) -> tuple[list[Alert], list[Recommendation]]:
    """告警与建议分开展示（结构上互不嵌套）。"""
    return alerts, recommendations
