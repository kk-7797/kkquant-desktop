"""写操作编排（REQ-AGT-12/13/14/15）：准备 → 确认 → 执行 → 失败补偿 → 幂等。

流程：
1. ``prepare`` 生成确认单（基于最终校验后入参）与显式步骤计划，并为每步生成幂等键；
2. ``execute`` 先校验确认单（有效期/参数一致性/已批准），再按幂等键去重；
3. 多步串行执行，任一步失败即中止并按逆序补偿已完成步骤；
4. 成功后落地幂等结果，重复指令只执行一次。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from ..catalog.models import CapabilityEntry
from .confirmation.models import ChangeItem, Confirmation
from .confirmation.service import ConfirmationService
from .idempotency.manager import IdempotencyManager
from .plan.models import StepPlan
from .plan.planner import StepPlanner
from .rollback.executor import RollbackExecutor
from .rollback.models import RollbackPlan, RollbackStep

__all__ = ["PreparedWrite", "WriteFlow"]


def _hash(args: dict[str, Any]) -> str:
    material = json.dumps(args or {}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


@dataclass
class PreparedWrite:
    command_id: str
    confirmation: Confirmation
    plan: StepPlan
    args_hash: str = ""


class WriteFlow:
    def __init__(self, invoker: Any,
                 planner: StepPlanner | None = None,
                 confirmations: ConfirmationService | None = None,
                 idempotency: IdempotencyManager | None = None,
                 rollback_resolver: Any | None = None) -> None:
        self.invoker = invoker
        self.planner = planner or StepPlanner()
        self.confirmations = confirmations or ConfirmationService()
        self.idempotency = idempotency or IdempotencyManager()
        self.rollback_resolver = rollback_resolver
        self.rollback = RollbackExecutor(self._compensate)

    # ------------------------------------------------------------------
    # 准备
    # ------------------------------------------------------------------
    def prepare(self, command_id: str, entry: CapabilityEntry, args: dict[str, Any],
                *, steps: list[dict[str, Any]] | None = None,
                change_preview: list[ChangeItem] | None = None,
                impact_scope: str = "", rollback_desc: str = "",
                channel: str = "text", ttl_secs: int | None = None) -> PreparedWrite:
        args_hash = _hash(args)
        confirmation = self.confirmations.create(
            command_id=command_id,
            risk_level=entry.risk_level,
            args_hash=args_hash,
            change_preview=change_preview,
            impact_scope=impact_scope,
            rollback_desc=rollback_desc,
            channel=channel,
            ttl_secs=ttl_secs,
        )
        raw_steps = steps or [{"capability_id": entry.capability_id, "args": args}]
        plan = self.planner.plan(command_id, raw_steps)
        for step in plan.steps:
            if not step.idempotency_key:
                step.idempotency_key = self.idempotency.key_for(
                    command_id, step.capability_id, step.args)
        return PreparedWrite(command_id=command_id, confirmation=confirmation,
                             plan=plan, args_hash=args_hash)

    # ------------------------------------------------------------------
    # 执行
    # ------------------------------------------------------------------
    async def execute(self, prepared: PreparedWrite,
                      current_args_hash: str | None = None) -> dict[str, Any]:
        item = self.confirmations.verify(
            prepared.confirmation.confirmation_id, current_args_hash)

        command_key = prepared.plan.steps[0].idempotency_key
        cached = self.idempotency.begin(command_key)
        if cached is not None:
            return {"status": "deduplicated", "confirmation_id": item.confirmation_id,
                    "result": cached}

        completed = []
        results: list[dict[str, Any]] = []
        for step in prepared.plan.steps:
            try:
                output = await self.invoker.invoke(step.capability_id, step.args)
            except Exception as exc:  # noqa: BLE001 - 单步失败即中止并补偿
                plan = self._build_rollback(prepared.command_id, completed)
                compensation = await self.rollback.execute(plan)
                return {
                    "status": "failed",
                    "confirmation_id": item.confirmation_id,
                    "completed": [s.step_no for s in completed],
                    "error": str(exc),
                    "compensation": compensation.to_dict(),
                }
            completed.append(step)
            results.append({"step_no": step.step_no, "result": output})

        self.idempotency.mark_done(command_key, results)
        return {"status": "ok", "confirmation_id": item.confirmation_id, "results": results}

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _build_rollback(self, command_id: str, completed: list[Any]) -> RollbackPlan:
        steps: list[RollbackStep] = []
        for step in completed:
            comp = None
            if callable(self.rollback_resolver):
                comp = self.rollback_resolver(step.capability_id, step.args)
            if comp is None:
                return RollbackPlan(command_id=command_id, reversibility="irreversible")
            steps.append(RollbackStep(
                step_no=step.step_no,
                compensation_capability_id=comp,
                args=step.args,
                idempotency_key=step.idempotency_key,
            ))
        return RollbackPlan(command_id=command_id, reversibility="reversible", steps=steps)

    async def _compensate(self, capability_id: str, args: dict[str, Any]) -> Any:
        return await self.invoker.invoke(capability_id, args)
