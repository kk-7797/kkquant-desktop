"""M2 可逆写操作测试（T-AGT-017～024，REQ-AGT-11/12/13/14/15）。"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.catalog.models import CapabilityEntry
from quant_desk.console.confirmation.service import (
    ConfirmationService,
    ConfirmExpired,
    ConfirmParamChanged,
)
from quant_desk.console.idempotency.manager import IdempotencyManager
from quant_desk.console.invoke.invoker import CapabilityInvoker
from quant_desk.console.plan.planner import PlanError, StepPlanner
from quant_desk.console.rollback.executor import RollbackExecutor
from quant_desk.console.rollback.models import RollbackPlan, RollbackStep
from quant_desk.console.validate.business_rules import validate_business_rules
from quant_desk.console.write_flow import WriteFlow


def _write_entry(cid: str, semantic: str = "写操作", route: str = "/x") -> CapabilityEntry:
    return CapabilityEntry(
        capability_id=cid, semantic_name=semantic, source_system="wang-z",
        route=route, method="POST", input_schema={"type": "object"},
        output_schema={"type": "object"}, risk_level="reversible_write",
        required_scope="reversible_write", idempotency="required", timeout_ms=15000,
        rate_limit="", confirmation="single", rollback_ref="delete_user",
        contract_version="v1")


class FakeInvoker(CapabilityInvoker):
    def __init__(self, fail_on: str | None = None) -> None:
        super().__init__()
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_on = fail_on

    async def invoke(self, capability_id: str, args: dict[str, Any],
                     method: str = "POST") -> Any:
        self.calls.append((capability_id, args))
        if capability_id == self.fail_on:
            raise RuntimeError(f"上游失败：{capability_id}")
        return {"ok": capability_id}


# ---------------------------------------------------------------------------
# 业务规则
# ---------------------------------------------------------------------------
def test_business_rule_quantity_must_be_lot_multiple():
    errors = validate_business_rules({"code": "600519", "quantity": 150})
    assert any(e.field == "quantity" and "100" in e.reason for e in errors)
    assert validate_business_rules({"code": "600519", "quantity": 200}) == []


def test_business_rule_code_and_amount():
    errors = validate_business_rules({"code": "60051", "amount": -1})
    fields = {e.field for e in errors}
    assert "code" in fields and "amount" in fields


def test_business_rule_account_ownership():
    def _checker(alias: str) -> str | None:
        return None if alias == "main" else "账户不属于当前用户"

    errors = validate_business_rules({"account_alias": "other"}, _checker)
    assert errors and errors[0].field == "account_alias"


# ---------------------------------------------------------------------------
# 步骤计划
# ---------------------------------------------------------------------------
def test_planner_builds_serial_plan_and_rejects_too_many_steps():
    planner = StepPlanner(max_steps=5)
    plan = planner.plan("cmd1", [
        {"capability_id": "create_user"},
        {"capability_id": "bind_role"},
        {"capability_id": "notify"},
    ])
    assert [s.step_no for s in plan.steps] == [1, 2, 3]
    assert plan.steps[1].depends_on == [1]

    with pytest.raises(PlanError):
        planner.plan("cmd1", [{"capability_id": f"c{i}"} for i in range(6)])


def test_planner_rejects_forward_dependency():
    with pytest.raises(PlanError):
        StepPlanner().plan("cmd1", [
            {"capability_id": "a", "depends_on": [2]},
            {"capability_id": "b"},
        ])


# ---------------------------------------------------------------------------
# 幂等
# ---------------------------------------------------------------------------
def test_idempotency_key_stable_and_dedupe():
    manager = IdempotencyManager()
    k1 = manager.key_for("s1", "create_user", {"username": "alice"})
    k2 = manager.key_for("s1", "create_user", {"username": "alice"})
    k3 = manager.key_for("s1", "create_user", {"username": "bob"})
    assert k1 == k2 != k3

    assert manager.begin(k1) is None
    manager.mark_done(k1, {"id": 1})
    assert manager.begin(k1) == {"id": 1}


def test_idempotency_timeout_unknown_requires_reconcile():
    manager = IdempotencyManager()
    key = manager.key_for("s1", "create_user", {})
    manager.mark_timeout_unknown(key)
    assert manager.requires_reconcile(key) is True
    assert manager.begin(key) is None


# ---------------------------------------------------------------------------
# 确认单
# ---------------------------------------------------------------------------
def test_read_risk_needs_no_confirmation():
    service = ConfirmationService()
    item = service.create("cmd1", "read", args_hash="h")
    assert item.decision == "approved"
    service.verify(item.confirmation_id, "h")


def test_confirmation_expiry_and_param_change():
    service = ConfirmationService(ttl_secs=10)
    item = service.create("cmd1", "reversible_write", args_hash="h", ttl_secs=1)
    assert item.decision == "pending"
    service.approve(item.confirmation_id, "alice", "h")

    with pytest.raises(ConfirmParamChanged):
        service.verify(item.confirmation_id, "changed")

    service.clock = lambda: item.expires_at + 1
    with pytest.raises(ConfirmExpired):
        service.verify(item.confirmation_id, "h")


def test_confirmation_ttl_capped_at_max():
    service = ConfirmationService(ttl_secs=300, max_ttl_secs=900)
    item = service.create("cmd1", "reversible_write", args_hash="h", ttl_secs=9999)
    assert item.expires_at - service.clock() <= 900


# ---------------------------------------------------------------------------
# 回滚执行
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_rollback_executes_in_reverse_order():
    calls: list[str] = []

    async def _invoke(capability_id: str, args: dict[str, Any]) -> Any:
        calls.append(capability_id)
        return {"ok": capability_id}

    executor = RollbackExecutor(_invoke)
    plan = RollbackPlan("cmd1", steps=[
        RollbackStep(1, "undo_a"), RollbackStep(2, "undo_b")])
    result = await executor.execute(plan)
    assert result.final_status == "rolled_back"
    assert calls == ["undo_b", "undo_a"]


@pytest.mark.asyncio
async def test_rollback_stops_and_lists_manual_on_failure():
    async def _invoke(capability_id: str, args: dict[str, Any]) -> Any:
        if capability_id == "undo_b":
            raise RuntimeError("补偿失败")
        return {"ok": capability_id}

    executor = RollbackExecutor(_invoke)
    plan = RollbackPlan("cmd1", steps=[RollbackStep(1, "undo_a"),
                                       RollbackStep(2, "undo_b")])
    result = await executor.execute(plan)
    assert result.final_status == "failed"
    assert result.manual_required == ["undo_b", "undo_a"]


# ---------------------------------------------------------------------------
# 写流程：成功 / 去重 / 失败补偿
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_write_flow_success_is_idempotent():
    invoker = FakeInvoker()
    flow = WriteFlow(invoker)
    entry = _write_entry("create_user")
    prepared = flow.prepare("cmd1", entry, {"username": "alice"}, steps=[
        {"capability_id": "create_user", "args": {"username": "alice"}},
        {"capability_id": "bind_role", "args": {"role": "admin"}},
    ])
    flow.confirmations.approve(prepared.confirmation.confirmation_id, "alice")

    first = await flow.execute(prepared)
    assert first["status"] == "ok"
    assert [c[0] for c in invoker.calls] == ["create_user", "bind_role"]

    second = await flow.execute(prepared)
    assert second["status"] == "deduplicated"
    assert len(invoker.calls) == 2  # 未重复执行


@pytest.mark.asyncio
async def test_write_flow_step2_failure_compensates():
    invoker = FakeInvoker(fail_on="bind_role")
    flow = WriteFlow(invoker,
                     rollback_resolver=lambda cid, args: "delete_user" if cid == "create_user"
                     else None)
    entry = _write_entry("create_user")
    prepared = flow.prepare("cmd1", entry, {"username": "alice"}, steps=[
        {"capability_id": "create_user", "args": {"username": "alice"}},
        {"capability_id": "bind_role", "args": {"role": "admin"}},
    ])
    flow.confirmations.approve(prepared.confirmation.confirmation_id, "alice")

    result = await flow.execute(prepared)
    assert result["status"] == "failed"
    assert result["completed"] == [1]
    assert result["compensation"]["final_status"] == "rolled_back"
    # create_user 成功 → bind_role 失败 → delete_user 补偿
    assert [c[0] for c in invoker.calls] == ["create_user", "bind_role", "delete_user"]
