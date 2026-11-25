"""策略模块测试：沙箱校验 + CRUD + 版本管理 + 状态流转。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.strategy import (
    StrategyCreate,
    StrategyService,
    StrategyStateError,
    StrategyStore,
    StrategyUpdate,
    check_sandbox,
)


@pytest.fixture
async def svc(tmp_path: Path) -> StrategyService:
    return StrategyService(StrategyStore(tmp_path / "strat.db"))


# --- 沙箱校验 -------------------------------------------------------------

def test_sandbox_clean_code_passes():
    # 只有历史模板那一行 import 放行（加载器会剥掉）；策略本身用 bt 命名空间
    code = "import backtrader as bt\nclass S(bt.Strategy):\n    pass"
    result = check_sandbox(code)
    assert result.passed, result.errors


def test_sandbox_extra_import_rejected():
    """以前这里放行 numpy，但加载器 exec 根本没有 __import__：
    保存能过、回测才报错，反馈点在错误的地方。现在两边统一为"不允许 import"。"""
    code = "import numpy as np\nx = np.mean([1,2,3])"
    result = check_sandbox(code)
    assert not result.passed
    assert any("import" in e for e in result.errors)


def test_sandbox_dangerous_import_rejected():
    code = "import os\nos.system('rm -rf /')"
    result = check_sandbox(code)
    assert not result.passed
    assert any("os" in e for e in result.errors)


def test_sandbox_eval_rejected():
    code = "x = eval('1+1')"
    result = check_sandbox(code)
    assert not result.passed
    assert any("eval" in e for e in result.errors)


def test_sandbox_future_function_rejected():
    code = "price = self.data.close[1]"
    result = check_sandbox(code)
    assert not result.passed
    assert any("未来" in e for e in result.errors)


def test_sandbox_open_rejected():
    code = "f = open('/etc/passwd')"
    result = check_sandbox(code)
    assert not result.passed


def test_sandbox_syntax_error():
    result = check_sandbox("def x(:")
    assert not result.passed
    assert any("语法" in e for e in result.errors)


# --- 策略 CRUD -----------------------------------------------------------

@pytest.mark.asyncio
async def test_create_strategy(svc: StrategyService):
    s = await svc.create(StrategyCreate(
        name="双均线", code="import backtrader as bt",
        explanation="赌趋势延续", tags=["trend"]))
    assert s.id.startswith("strat-")
    assert s.status == "draft"
    assert s.version == 1


@pytest.mark.asyncio
async def test_list_by_status(svc: StrategyService):
    s1 = await svc.create(StrategyCreate(name="A", code="x=1"))
    await svc.transition_status(s1.id, "verified")
    await svc.create(StrategyCreate(name="B", code="x=2"))
    drafts = await svc.list(status="draft")
    verified = await svc.list(status="verified")
    assert len(drafts) == 1 and len(verified) == 1


@pytest.mark.asyncio
async def test_update_code_increments_version(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    updated = await svc.update(s.id, StrategyUpdate(code="x=2"))
    assert updated.version == 2
    versions = await svc.list_versions(s.id)
    assert len(versions) == 2


@pytest.mark.asyncio
async def test_partial_params_update_keeps_template_and_assumptions(svc: StrategyService):
    """只改一个参数不能把 template / 六项假设整块冲掉（W5-5 探针抓到的坑）。"""
    s = await svc.create(StrategyCreate(
        name="A", code="x=1",
        params={"template": "sma_cross", "fast": 5, "slow": 20,
                "assumptions": {"market": "A股", "symbol": "600000"}}))
    updated = await svc.update(s.id, StrategyUpdate(params={"fast": 10}))
    assert updated.params["fast"] == 10
    assert updated.params["template"] == "sma_cross"
    assert updated.params["assumptions"]["market"] == "A股"
    assert updated.params["slow"] == 20

    replaced = await svc.update(s.id, StrategyUpdate(
        params={"template": "macd_cross"}, replace_params=True))
    assert replaced.params == {"template": "macd_cross"}


@pytest.mark.asyncio
async def test_rollback_to_version(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="v1"))
    await svc.update(s.id, StrategyUpdate(code="v2"))
    rolled = await svc.rollback(s.id, 1)
    assert rolled is not None
    assert rolled.code == "v1"
    assert rolled.status == "draft"


@pytest.mark.asyncio
async def test_delete_strategy(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    ok = await svc.delete(s.id)
    assert ok
    assert await svc.get(s.id) is None


# --- 状态流转 -------------------------------------------------------------

@pytest.mark.asyncio
async def test_valid_transition_draft_to_verified(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    result = await svc.transition_status(s.id, "verified")
    assert result.status == "verified"


@pytest.mark.asyncio
async def test_invalid_transition_draft_to_live_rejected(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    with pytest.raises(StrategyStateError, match="不能转到"):
        await svc.transition_status(s.id, "live")


@pytest.mark.asyncio
async def test_any_state_can_stop(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    await svc.transition_status(s.id, "verified")
    result = await svc.transition_status(s.id, "stopped")
    assert result.status == "stopped"


@pytest.mark.asyncio
async def test_stopped_can_rollback_to_draft(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    await svc.transition_status(s.id, "stopped")
    result = await svc.transition_status(s.id, "draft")
    assert result.status == "draft"


# --- 回测记录 -------------------------------------------------------------

@pytest.mark.asyncio
async def test_save_and_list_backtest(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    bt = await svc.save_backtest(s.id, "USHA", "600000", 500,
                                 {"return_pct": 12.4, "win_rate": 55})
    assert bt.id.startswith("bt-")
    bts = await svc.list_backtests(s.id)
    assert len(bts) == 1
    assert bts[0].result["return_pct"] == 12.4


# --- 持久化 ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_persistence(tmp_path: Path):
    store1 = StrategyStore(tmp_path / "p.db")
    svc1 = StrategyService(store1)
    s = await svc1.create(StrategyCreate(name="A", code="x=1"))
    store1.close()
    store2 = StrategyStore(tmp_path / "p.db")
    svc2 = StrategyService(store2)
    loaded = await svc2.get(s.id)
    assert loaded is not None and loaded.name == "A"
    store2.close()

# --- D3 转存前置：cloud_link ---------------------------------------------

async def test_link_to_cloud_marks_state_and_cloud_id(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    assert s.storage_state == "local_only"
    assert s.cloud_id is None
    assert s.rev == 0

    linked = await svc.link_to_cloud(s.id, "cloud-001")
    assert linked is not None
    assert linked.storage_state == "cloud_linked"
    assert linked.cloud_id == "cloud-001"
    assert linked.rev == 1
    # 转存不改运行位置：跑在哪儿是用户另一次显式选择
    assert linked.run_target == "local"


async def test_link_to_cloud_same_cloud_id_is_idempotent(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    first = await svc.link_to_cloud(s.id, "cloud-001", 1)
    second = await svc.link_to_cloud(s.id, "cloud-001", 9)
    assert first is not None and second is not None
    assert first.rev == second.rev == 1, "重复登记同一个 cloud_id 不该刷版本号"


async def test_link_to_cloud_rejects_blank_cloud_id(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    with pytest.raises(ValueError):
        await svc.link_to_cloud(s.id, "   ")


async def test_link_to_cloud_unknown_strategy_returns_none(svc: StrategyService):
    assert await svc.link_to_cloud("no-such-id", "cloud-001") is None


# --- D3 反向动作：cloud_unlink -------------------------------------------

async def test_unlink_from_cloud_back_to_local_only(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    await svc.link_to_cloud(s.id, "cloud-001", 3)
    # 云端运行意图：取消转存后必须回落 local，不能指向不存在的副本
    svc.store._conn.execute(
        "UPDATE strategy SET run_target='cloud' WHERE id=?", (s.id,))
    svc.store._conn.commit()

    unlinked = await svc.unlink_from_cloud(s.id)

    assert unlinked.storage_state == "local_only"
    assert unlinked.cloud_id is None
    assert unlinked.rev == 0
    assert unlinked.run_target == "local"


async def test_unlink_from_cloud_is_idempotent(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    first = await svc.unlink_from_cloud(s.id)   # 本来就没转存
    second = await svc.unlink_from_cloud(s.id)
    assert first.storage_state == second.storage_state == "local_only"
    assert second.cloud_id is None


async def test_unlink_from_cloud_unknown_strategy_returns_none(svc: StrategyService):
    assert await svc.unlink_from_cloud("no-such-id") is None
