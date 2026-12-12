"""回滚计划数据结构（REQ-AGT-15）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["RollbackStep", "RollbackResult", "RollbackPlan"]

REVERSIBILITY = ("reversible", "compensable", "irreversible")


@dataclass
class RollbackStep:
    step_no: int
    compensation_capability_id: str
    args: dict[str, Any] = field(default_factory=dict)
    idempotency_key: str = ""
    expected: str = ""


@dataclass
class RollbackResult:
    step_no: int
    capability_id: str
    ok: bool
    result: Any = None
    error: str = ""


@dataclass
class RollbackPlan:
    command_id: str
    reversibility: str = "reversible"
    steps: list[RollbackStep] = field(default_factory=list)
    results: list[RollbackResult] = field(default_factory=list)
    manual_required: list[str] = field(default_factory=list)
    final_status: str = "pending"      # rolled_back | failed | manual_required

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "reversibility": self.reversibility,
            "steps": [{"step_no": s.step_no,
                       "compensation_capability_id": s.compensation_capability_id}
                      for s in self.steps],
            "results": [{"step_no": r.step_no, "capability_id": r.capability_id,
                         "ok": r.ok, "result": r.result, "error": r.error}
                        for r in self.results],
            "manual_required": self.manual_required,
            "final_status": self.final_status,
        }
