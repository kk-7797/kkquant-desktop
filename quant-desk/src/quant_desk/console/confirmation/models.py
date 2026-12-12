"""确认单数据结构（REQ-AGT-14）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["ChangeItem", "Confirmation", "CONFIRMATION_DECISIONS"]

CONFIRMATION_DECISIONS = ("pending", "approved", "rejected", "expired")


@dataclass
class ChangeItem:
    field: str
    before: Any
    after: Any


@dataclass
class Confirmation:
    confirmation_id: str
    command_id: str
    risk_level: str
    confirmation_strength: str
    args_hash: str
    expires_at: float
    change_preview: list[ChangeItem] = field(default_factory=list)
    impact_scope: str = ""
    rollback_desc: str = ""
    decision: str = "pending"
    confirmer: str = ""
    channel: str = "text"

    def to_dict(self) -> dict[str, Any]:
        return {
            "confirmation_id": self.confirmation_id,
            "command_id": self.command_id,
            "risk_level": self.risk_level,
            "confirmation_strength": self.confirmation_strength,
            "change_preview": [
                {"field": c.field, "before": c.before, "after": c.after}
                for c in self.change_preview
            ],
            "impact_scope": self.impact_scope,
            "rollback_desc": self.rollback_desc,
            "decision": self.decision,
            "confirmer": self.confirmer,
            "channel": self.channel,
            "expires_at": self.expires_at,
        }
