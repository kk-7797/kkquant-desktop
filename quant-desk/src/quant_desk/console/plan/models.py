"""步骤计划数据结构（REQ-AGT-12）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["PlanStep", "StepPlan"]


@dataclass
class PlanStep:
    step_no: int
    capability_id: str
    args: dict[str, Any] = field(default_factory=dict)
    depends_on: list[int] = field(default_factory=list)
    idempotency_key: str = ""
    on_fail: str = "abort"          # abort：单步失败即中止后续


@dataclass
class StepPlan:
    command_id: str
    mode: str = "serial"
    steps: list[PlanStep] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "mode": self.mode,
            "steps": [
                {
                    "step_no": s.step_no,
                    "capability_id": s.capability_id,
                    "args": s.args,
                    "depends_on": s.depends_on,
                    "idempotency_key": s.idempotency_key,
                    "on_fail": s.on_fail,
                }
                for s in self.steps
            ],
        }
