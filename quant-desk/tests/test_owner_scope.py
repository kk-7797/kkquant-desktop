"""owner_scope 透传守护测试（回归）。

背景：owner_scope 迁移只做了一半——Store 层已支持按归属过滤，Service 层没跟，
但 ``api/app.py`` 已经按新签名调用，于是 ``/api/advice``、``/api/advice/stats``、
``/api/strategy``、``/api/memory``、``/api/signals`` 全部 TypeError → 500。
个人端「待你处理 / 我的策略 / 最近复盘」三块因此永远是错误态。

这些用例锁住三件事：
1. Service 的 owner_scope 关键字必须存在并一路传到 Store（漏传即 TypeError）；
2. PERSON 与 GUEST 同库不互相看见（退出登录不清库、两态互不覆盖）；
3. 策略产生的信号转建议后，建议归属与策略归属一致（否则个人端永远看不到自己策略的建议）。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.advice import (
    AdviceCreate,
    AdviceDecide,
    AdviceService,
    AdviceStore,
)
from quant_desk.advice.signal_models import StrategySignalCreate
from quant_desk.memory import (
    MemoryCreate,
    MemoryService,
    MemoryStore,
    MemoryUpdate,
)
from quant_desk.strategy import StrategyCreate, StrategyService, StrategyStore


@pytest.fixture
def advice_service(tmp_path: Path) -> AdviceService:
    return AdviceService(AdviceStore(tmp_path / "advice.db"))


@pytest.fixture
def strategy_service(tmp_path: Path) -> StrategyService:
    return StrategyService(StrategyStore(tmp_path / "strategy.db"))


@pytest.fixture
def memory_service(tmp_path: Path) -> MemoryService:
    return MemoryService(MemoryStore(tmp_path / "memory.db"))


def _advice_req(symbol: str = "600000") -> AdviceCreate:
    return AdviceCreate(
        symbol=symbol, market="USHA", side="buy", qty=100,
        price_ref=8.5, stop_loss=8.3, thesis="归属测试",
        confidence="medium", evidence={"k": "v"},
    )


# --- 建议台账 -------------------------------------------------------------

async def test_advice_create_accepts_owner_scope(advice_service: AdviceService):
    """漏传 owner_scope 时 store 会 TypeError；这里直接锁住 API 依赖的签名。"""
    advice = await advice_service.create(_advice_req(), owner_scope="PERSON")
    assert advice.status == "proposed"
    assert advice.id.startswith("adv-")


async def test_advice_list_isolates_guest_and_person(advice_service: AdviceService):
    guest = await advice_service.create(_advice_req("000001"), owner_scope="GUEST")
    person = await advice_service.create(_advice_req("600519"), owner_scope="PERSON")

    person_items = await advice_service.list(status="proposed", owner_scope="PERSON")
    guest_items = await advice_service.list(status="proposed", owner_scope="GUEST")

    assert [a.id for a in person_items] == [person.id]
    assert [a.id for a in guest_items] == [guest.id]
    # 不传 owner_scope 时退回全量（MCP/CLI 旧调用方兼容）
    assert len(await advice_service.list(status="proposed")) == 2


async def test_advice_stats_accepts_owner_scope(advice_service: AdviceService):
    guest = await advice_service.create(_advice_req("000001"), owner_scope="GUEST")
    person = await advice_service.create(_advice_req("600519"), owner_scope="PERSON")
    await advice_service.decide(person.id, AdviceDecide(decision="accept"))
    await advice_service.decide(guest.id, AdviceDecide(decision="reject", reject_reason="disagree_logic"))

    person_stats = await advice_service.stats("week", owner_scope="PERSON")
    guest_stats = await advice_service.stats("week", owner_scope="GUEST")

    assert person_stats.total == 1
    assert person_stats.accepted == 1
    assert guest_stats.total == 1
    assert guest_stats.rejected == 1


async def test_advice_expire_accepts_owner_scope(advice_service: AdviceService):
    """过期清理只清自己那一态，不能把另一态的 proposed 一起清掉。"""
    await advice_service.create(_advice_req("000001"), owner_scope="GUEST")
    await advice_service.create(_advice_req("600519"), owner_scope="PERSON")

    # 两条都是今天的建议，T+1 未到期，数量应为 0（关键是调用不报错）
    assert await advice_service.expire_stale(owner_scope="PERSON") == 0

    remaining = await advice_service.list(status="proposed", owner_scope="GUEST")
    assert len(remaining) == 1


async def test_signal_advice_inherits_strategy_owner(advice_service: AdviceService):
    """策略信号转建议后归属必须跟随策略，否则个人端「待你处理」查不到。"""
    sig = await advice_service.create_signal(
        StrategySignalCreate(
            strategy_id="str-1", symbol="600519", market="USHA",
            side="buy", qty=100, price_ref=1700.0, stop_loss=1600.0,
            reason="突破20日新高", is_paper=True,
        ),
        owner_scope="PERSON",
    )
    assert sig.advice_id

    person_items = await advice_service.list(status="proposed", owner_scope="PERSON")
    assert [a.id for a in person_items] == [sig.advice_id]
    assert await advice_service.list(status="proposed", owner_scope="GUEST") == []


async def test_signal_fee_snapshot_roundtrip(advice_service: AdviceService):
    """信号台账要能追回成交价、成交金额、费用拆分与费率快照。"""
    sig = await advice_service.create_signal(
        StrategySignalCreate(
            strategy_id="str-fee", symbol="600519", market="USHA",
            side="buy", qty=100, price_ref=1700.0, reason="费用快照",
            is_paper=True, auto_executed=True,
            account_slot=2, account_name="普通户",
            fill_price=1700.5, amount=170050.0,
            commission=51.02, stamp_duty=0.0, transfer_fee=1.70,
            total_fee=52.72, fee_source="paper",
            fee_profile={"commission_rate": 0.0003, "min_commission": 5.0,
                         "stamp_duty_rate": 0.001,
                         "transfer_fee_rate": 0.00001},
        ),
        owner_scope="PERSON",
    )

    loaded = advice_service.store.get_signal(sig.id)
    assert loaded is not None
    assert loaded.account_slot == 2 and loaded.account_name == "普通户"
    assert loaded.fill_price == 1700.5
    assert loaded.amount == 170050.0
    assert loaded.commission == 51.02
    assert loaded.transfer_fee == 1.70
    assert loaded.total_fee == 52.72
    assert loaded.fee_source == "paper"
    assert loaded.fee_profile["stamp_duty_rate"] == 0.001


# --- 策略 -----------------------------------------------------------------

def _strategy_req(name: str = "均线突破") -> StrategyCreate:
    return StrategyCreate(
        name=name, code="def initialize(context):\n    pass\n",
        explanation="5 日上穿 20 日买入",
    )


async def test_strategy_list_accepts_owner_scope(strategy_service: StrategyService):
    guest = await strategy_service.create(_strategy_req("游客策略"), owner_scope="GUEST")
    person = await strategy_service.create(
        _strategy_req("我的策略"), owner_scope="PERSON", owner_id="u-1")

    person_items = await strategy_service.list(
        owner_scope="PERSON", owner_id="u-1")
    guest_items = await strategy_service.list(owner_scope="GUEST")

    assert [s.id for s in person_items] == [person.id]
    assert [s.id for s in guest_items] == [guest.id]


async def test_save_backtest_accepts_owner_scope(strategy_service: StrategyService):
    """/api/strategy/generate 会把 owner_scope 传给 save_backtest，漏传时异常被吞成「回测失败」。"""
    s = await strategy_service.create(
        _strategy_req(), owner_scope="PERSON", owner_id="u-1")
    bt = await strategy_service.save_backtest(
        s.id, "USHA", "600519", 500, {"return_pct": 12.4}, owner_scope="PERSON")
    assert bt.strategy_id == s.id
    assert bt.result["return_pct"] == 12.4


# --- 记忆 -----------------------------------------------------------------

async def test_memory_crud_accepts_owner_scope(memory_service: MemoryService):
    guest = await memory_service.create(
        MemoryCreate(category="preference", key="risk_preference",
                     value="回撤优先", source="manual"),
        owner_scope="GUEST")
    person = await memory_service.create(
        MemoryCreate(category="preference", key="risk_preference",
                     value="收益优先", source="manual"),
        owner_scope="PERSON")

    person_items = await memory_service.list(owner_scope="PERSON")
    assert [m.id for m in person_items] == [person.id]

    updated = await memory_service.update(
        person.id, MemoryUpdate(value="均衡"), owner_scope="PERSON")
    assert updated is not None and updated.value == "均衡"

    assert await memory_service.delete(guest.id, owner_scope="PERSON") is False
    assert await memory_service.delete(person.id, owner_scope="PERSON") is True


# --- 运行实例 -------------------------------------------------------------

def test_run_routes_reject_other_owner(tmp_path: Path):
    """运行实例的明细/停止/删除/手动触发必须校验归属：越权一律 404，不泄露是否存在。"""
    from fastapi import HTTPException

    from quant_desk.api.app import OwnerContext, require_run_owned
    from quant_desk.runner import RunStore
    from quant_desk.runner.store import RunInstance

    store = RunStore(tmp_path / "runs.db")
    store.create(RunInstance(id="p1", strategy_id="s1", strategy_name="A",
                             mode="sim", channel="paper", symbols=[],
                             owner_scope="PERSON", owner_id="u1"))
    store.create(RunInstance(id="g1", strategy_id="s2", strategy_name="B",
                             mode="sim", channel="paper", symbols=[]))

    guest = OwnerContext(owner_scope="GUEST", owner_id="")
    u1 = OwnerContext(owner_scope="PERSON", owner_id="u1")
    u2 = OwnerContext(owner_scope="PERSON", owner_id="u2")

    assert require_run_owned(store, "p1", u1).id == "p1"
    assert require_run_owned(store, "g1", guest).id == "g1"
    for ctx, run_id in ((u2, "p1"), (guest, "p1"), (u1, "g1")):
        with pytest.raises(HTTPException) as exc:
            require_run_owned(store, run_id, ctx)
        assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        require_run_owned(store, "nope", u1)
    assert exc.value.status_code == 404
