"""信任阶梯契约（S3 / B3）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["TrustStatus"]


@dataclass
class TrustStatus:
    current_level: str
    target_level: str
    dry_run: bool
    days_elapsed: int
    days_needed: int
    win_rate: float
    win_rate_needed: float
    samples: int
    samples_needed: int
    incidents: int
    guardrails: dict[str, Any] = field(default_factory=dict)
    can_upgrade: bool = False
    blockers: list[str] = field(default_factory=list)
