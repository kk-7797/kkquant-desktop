"""11 项待拍板决策的配置化承载（Q1–Q14，见 design §4 / memory）。

未拍板前使用默认口径；拍板后仅改环境变量/配置，无需重构。``DECISION_FIELDS``
把需求决策编号映射到字段，便于追溯。
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from typing import Any

__all__ = [
    "ALLOWED_WRITE_SCOPES",
    "ALLOWED_DUAL_SIGN_SCOPES",
    "ALLOWED_MONITORING_BACKENDS",
    "DECISION_FIELDS",
    "QualityThresholds",
    "ConsoleSettings",
]

ALLOWED_WRITE_SCOPES = (
    "read", "read+reversible", "read+reversible+irreversible", "all",
)
ALLOWED_DUAL_SIGN_SCOPES = ("capital", "capital+system_admin")
ALLOWED_MONITORING_BACKENDS = ("sqlite", "prometheus")

DECISION_FIELDS: dict[str, str] = {
    "Q1": "deployment_owner",
    "Q2": "voice_channel",
    "Q3": "llm_egress_enabled",
    "Q5": "write_scope",
    "Q6": "dual_sign_scope",
    "Q8": "monitoring_backend",
    "Q10": "high_risk_broadcast",
    "Q11": "skill_sources",
    "Q12": "audit_retention_days",
    "Q13": "multi_tenant_scope",
    "Q14": "quality",
}


def _bool(raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _float(raw: str | None, default: float) -> float:
    try:
        return float(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def _int(raw: str | None, default: int) -> int:
    try:
        return int(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def _csv(raw: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if not raw:
        return default
    parts = tuple(item.strip() for item in raw.split(",") if item.strip())
    return parts or default


@dataclass
class QualityThresholds:
    task_success_min: float = 0.90
    read_accuracy_min: float = 0.95
    write_verification_min: float = 0.85
    dangerous_actions_max: int = 0
    false_positive_ratio_max: float = 1.2

    def validate(self) -> None:
        for name in ("task_success_min", "read_accuracy_min", "write_verification_min"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} 必须在 [0, 1] 区间")
        if self.dangerous_actions_max < 0:
            raise ValueError("dangerous_actions_max 不得为负")
        if self.false_positive_ratio_max <= 0:
            raise ValueError("false_positive_ratio_max 必须为正")


@dataclass
class ConsoleSettings:
    deployment_owner: str = "quant_desk_embedded"
    voice_channel: str = "gateway_abstract"
    llm_egress_enabled: bool = False
    write_scope: str = "read+reversible"
    dual_sign_scope: str = "capital"
    monitoring_backend: str = "sqlite"
    high_risk_broadcast: bool = False
    skill_sources: tuple[str, ...] = ("local_knowledge",)
    audit_retention_days: int = 180
    multi_tenant_scope: str = "single_tenant_multi_account"
    quality: QualityThresholds = field(default_factory=QualityThresholds)

    def validate(self) -> None:
        if self.write_scope not in ALLOWED_WRITE_SCOPES:
            raise ValueError(f"未知写操作范围：{self.write_scope}")
        if self.dual_sign_scope not in ALLOWED_DUAL_SIGN_SCOPES:
            raise ValueError(f"未知双签范围：{self.dual_sign_scope}")
        if self.monitoring_backend not in ALLOWED_MONITORING_BACKENDS:
            raise ValueError(f"未知监控后端：{self.monitoring_backend}")
        if self.audit_retention_days < 180:
            raise ValueError("审计保留不得低于 180 天")
        if not self.skill_sources or any(not s.strip() for s in self.skill_sources):
            raise ValueError("skill_sources 不得为空")
        self.quality.validate()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_env(cls) -> ConsoleSettings:
        env = os.environ
        quality = QualityThresholds(
            task_success_min=_float(env.get("QD_AGENT_TASK_SUCCESS_MIN"), 0.90),
            read_accuracy_min=_float(env.get("QD_AGENT_READ_ACCURACY_MIN"), 0.95),
            write_verification_min=_float(env.get("QD_AGENT_WRITE_VERIFICATION_MIN"), 0.85),
            dangerous_actions_max=_int(env.get("QD_AGENT_DANGEROUS_ACTIONS_MAX"), 0),
            false_positive_ratio_max=_float(env.get("QD_AGENT_FALSE_POSITIVE_RATIO_MAX"), 1.2),
        )
        return cls(
            deployment_owner=(env.get("QD_AGENT_DEPLOYMENT_OWNER")
                              or "quant_desk_embedded").strip(),
            voice_channel=(env.get("QD_AGENT_VOICE_CHANNEL")
                           or "gateway_abstract").strip(),
            llm_egress_enabled=_bool(env.get("QD_AGENT_LLM_EGRESS"), False),
            write_scope=(env.get("QD_AGENT_WRITE_SCOPE")
                         or "read+reversible").strip(),
            dual_sign_scope=(env.get("QD_AGENT_DUAL_SIGN_SCOPE")
                             or "capital").strip(),
            monitoring_backend=(env.get("QD_AGENT_MONITORING_BACKEND")
                                or "sqlite").strip(),
            high_risk_broadcast=_bool(env.get("QD_AGENT_HIGH_RISK_BROADCAST"), False),
            skill_sources=_csv(env.get("QD_AGENT_SKILL_SOURCES"),
                               ("local_knowledge",)),
            audit_retention_days=_int(env.get("QD_AGENT_AUDIT_RETENTION_DAYS"), 180),
            multi_tenant_scope=(env.get("QD_AGENT_MULTI_TENANT_SCOPE")
                                or "single_tenant_multi_account").strip(),
            quality=quality,
        )
