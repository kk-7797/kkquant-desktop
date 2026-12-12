"""步骤计划器（REQ-AGT-12）：多步串行、单步失败即中止、步骤数 ≤5。

超过 5 步拒绝并建议拆分；``depends_on`` 只能引用更早的步骤。
"""
from __future__ import annotations

from typing import Any

from .models import PlanStep, StepPlan

__all__ = ["PlanError", "StepPlanner"]


class PlanError(ValueError):
    """步骤计划不合法（超步数/依赖错误）。"""


class StepPlanner:
    def __init__(self, max_steps: int = 5) -> None:
        self.max_steps = max_steps

    def plan(self, command_id: str, steps: list[dict[str, Any]]) -> StepPlan:
        if not steps:
            raise PlanError("步骤计划不能为空")
        if len(steps) > self.max_steps:
            raise PlanError(f"步骤数 {len(steps)} 超过上限 {self.max_steps}，请拆分为多条指令")

        built: list[PlanStep] = []
        previous = 0
        for index, raw in enumerate(steps, start=1):
            capability_id = str(raw.get("capability_id") or "")
            if not capability_id:
                raise PlanError(f"第 {index} 步缺少 capability_id")
            depends_on = raw.get("depends_on")
            if depends_on is None:
                depends_on = [previous] if previous else []
            valid = [d for d in depends_on if isinstance(d, int) and 0 < d < index]
            if len(valid) != len(depends_on):
                raise PlanError(f"第 {index} 步依赖只能引用更早的步骤")
            built.append(PlanStep(
                step_no=index,
                capability_id=capability_id,
                args=raw.get("args") or {},
                depends_on=valid,
                idempotency_key=str(raw.get("idempotency_key") or ""),
                on_fail=str(raw.get("on_fail") or "abort"),
            ))
            previous = index

        return StepPlan(command_id=command_id, mode="serial", steps=built)
