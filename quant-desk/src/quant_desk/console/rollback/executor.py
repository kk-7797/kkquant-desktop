"""回滚执行器（REQ-AGT-15）。

多步失败按逆序补偿；可逆写用逆操作回滚，无逆操作写标注"不可回滚"；
补偿失败立即停止并输出"待人工"残留清单。
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from .models import RollbackPlan, RollbackResult

__all__ = ["RollbackExecutor"]

Invoke = Callable[[str, dict[str, Any]], Awaitable[Any]]


class RollbackExecutor:
    def __init__(self, invoke: Invoke) -> None:
        self.invoke = invoke

    async def execute(self, plan: RollbackPlan) -> RollbackPlan:
        if plan.reversibility == "irreversible":
            plan.final_status = "manual_required"
            plan.manual_required = [s.compensation_capability_id for s in plan.steps]
            return plan

        ordered = sorted(plan.steps, key=lambda s: s.step_no, reverse=True)
        for index, step in enumerate(ordered):
            try:
                result = await self.invoke(step.compensation_capability_id, step.args)
                plan.results.append(RollbackResult(
                    step_no=step.step_no,
                    capability_id=step.compensation_capability_id,
                    ok=True, result=result))
            except Exception as exc:  # noqa: BLE001 - 补偿失败要留痕并停止
                plan.results.append(RollbackResult(
                    step_no=step.step_no,
                    capability_id=step.compensation_capability_id,
                    ok=False, error=str(exc)))
                plan.final_status = "failed"
                plan.manual_required = [s.compensation_capability_id for s in ordered[index:]]
                return plan

        plan.final_status = "rolled_back"
        return plan
