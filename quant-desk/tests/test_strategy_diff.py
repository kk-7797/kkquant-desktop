"""W5-3 测试：版本 diff（旧/新参数对照）与逐项回滚。

DoD：diff 卡能逐项回滚到旧版本。
"""
from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio

from quant_desk.strategy import (
    StrategyCreate,
    StrategyService,
    StrategyStore,
    StrategyUpdate,
    apply_item_rollback,
    diff_versions,
    generate_from_template,
)
from quant_desk.strategy.draft import ASSUMPTION_SPECS, build_save_payload, DraftSaveRequest

ASSUMPTIONS = {s["key"]: "x" for s in ASSUMPTION_SPECS} | {"symbol": "600000"}


@pytest_asyncio.fixture
async def svc(tmp_path: Path) -> StrategyService:
    store = StrategyStore(tmp_path / "diff.db")
    yield StrategyService(store)
    store.close()


def _code(oversold: int) -> str:
    return generate_from_template("rsi_reversal", {"period": 14, "oversold": oversold})[0]


async def _create_templated(svc: StrategyService, oversold: int = 25) -> str:
    s = await svc.create(StrategyCreate(
        name="RSI 草稿", code=_code(oversold),
        params={"template": "rsi_reversal", "period": 14, "oversold": oversold,
                "assumptions": dict(ASSUMPTIONS)},
        explanation="均值回归", source="web"))
    return s.id


async def test_diff_lists_param_changes(svc: StrategyService):
    sid = await _create_templated(svc)
    await svc.update(sid, StrategyUpdate(
        code=_code(30),
        params={"template": "rsi_reversal", "period": 14, "oversold": 30,
                "assumptions": dict(ASSUMPTIONS)}))
    diff = await svc.diff_versions(sid, 1)
    assert diff is not None
    by_key = {i.key: i for i in diff.params}
    assert by_key["oversold"].old == 25 and by_key["oversold"].new == 30
    assert by_key["oversold"].changed
    assert not by_key["period"].changed
    assert by_key["symbol"].group == "assumptions"
    assert diff.code_changed
    assert diff.restorable and diff.changed_count >= 1


async def test_diff_marks_not_restorable_without_template(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="手写", code="x = 1", params={"a": 1}))
    await svc.update(s.id, StrategyUpdate(code="x = 2", params={"a": 2}))
    diff = await svc.diff_versions(s.id, 1)
    assert diff is not None and not diff.restorable
    assert "整版回滚" in diff.restorable_reason


async def test_rollback_single_param_regenerates_code(svc: StrategyService):
    sid = await _create_templated(svc, oversold=25)
    updated = await svc.update(sid, StrategyUpdate(
        code=_code(30),
        params={"template": "rsi_reversal", "period": 14, "oversold": 30,
                "assumptions": dict(ASSUMPTIONS)}))
    assert updated is not None and updated.version == 2

    result = await svc.rollback_items(sid, 1, ["oversold"])
    assert result.ok, result.error
    assert "oversold" in result.applied
    assert result.params["oversold"] == 25
    # 代码必须跟着回滚，否则界面 25、实际跑 30
    assert "oversold=25" in result.code
    assert result.sandbox and result.sandbox.passed
    assert result.strategy is not None
    assert result.strategy["version"] == 3, "回滚也要产生新版本，不回写历史"
    assert result.strategy["params"]["oversold"] == 25
    # 只回滚一个参数不能顺手冲掉来源标记和回测前提
    assert result.params["template"] == "rsi_reversal"
    assert result.params["assumptions"]["symbol"] == "600000"


async def test_rollback_multiple_items(svc: StrategyService):
    sid = await _create_templated(svc, oversold=25)
    await svc.update(sid, StrategyUpdate(
        code=generate_from_template("rsi_reversal", {"period": 14, "oversold": 80})[0],
        params={"template": "rsi_reversal", "period": 14, "oversold": 80,
                "assumptions": dict(ASSUMPTIONS)}))
    result = await svc.rollback_items(sid, 1, ["oversold", "period"])
    assert result.ok
    assert set(result.applied) == {"oversold", "period"}
    assert result.params["oversold"] == 25 and result.params["period"] == 14


async def test_rollback_assumption_only_keeps_code(svc: StrategyService):
    sid = await _create_templated(svc)
    new_assumptions = dict(ASSUMPTIONS) | {"capital": "50 万元"}
    await svc.update(sid, StrategyUpdate(
        code=_code(25),
        params={"template": "rsi_reversal", "period": 14, "oversold": 25,
                "assumptions": new_assumptions}))
    result = await svc.rollback_items(sid, 1, ["capital"])
    assert result.ok
    assert result.params["assumptions"]["capital"] == "x"
    assert "oversold=25" in result.code


async def test_rollback_refuses_when_template_unknown(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="手写", code="x = 1", params={"a": 1}))
    await svc.update(s.id, StrategyUpdate(code="x = 2", params={"a": 2}))
    result = await svc.rollback_items(s.id, 1, ["a"])
    assert not result.ok
    assert "模板来源" in result.error
    # 拒绝时不能留下半个新版本
    after = await svc.get(s.id)
    assert after is not None and after.version == 2


async def test_unknown_key_is_skipped_not_silently_applied(svc: StrategyService):
    sid = await _create_templated(svc)
    result = await svc.rollback_items(sid, 1, ["not_a_param"])
    assert not result.ok
    assert result.skipped == ["not_a_param"]


def test_draft_params_carry_template_for_future_rollback():
    payload = build_save_payload(DraftSaveRequest(
        prompt="RSI 超卖 25 买入 600000", assumptions=ASSUMPTIONS))
    assert payload.ok
    assert payload.params["template"] == "rsi_reversal"


async def test_diff_between_versions_snapshot_is_used(svc: StrategyService):
    """diff 比对的是版本快照，不是当前值——否则改完代码后看历史 diff 会串。"""
    sid = await _create_templated(svc)
    await svc.update(sid, StrategyUpdate(
        code=_code(30),
        params={"template": "rsi_reversal", "period": 14, "oversold": 30,
                "assumptions": dict(ASSUMPTIONS)}))
    await svc.update(sid, StrategyUpdate(
        code=_code(35),
        params={"template": "rsi_reversal", "period": 14, "oversold": 35,
                "assumptions": dict(ASSUMPTIONS)}))
    diff_1_2 = await svc.diff_versions(sid, 1, 2)
    assert diff_1_2 is not None
    assert {i.key: i for i in diff_1_2.params}["oversold"].new == 30
