"""advice / strategy_signal 的归属隔离（P2 债：补 owner_id 之后必须锁住的行为）。

背景：两张表此前只有 ``owner_scope``，同一台机器上所有登录账号的建议与信号都落在
同一批 ``PERSON`` 行上——A 能看到 B 的建议，冲突检测还会拿 B 的信号裁决 A。
这里用真实 sqlite 文件断言三件事：

1. 新写入的建议带账号 id，A 查不到 B 的；
2. 迁移前写下的「无主行」（``owner_id=''``）对账号仍可见，不会突然消失；
3. 两个账号对同一标的发同向信号不会互相合并（冲突检测按归属隔离）；
4. 归属对的决策能改、错的改不动。
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from quant_desk.advice.models import AdviceCreate, AdviceDecide, AdviceRevise
from quant_desk.advice.signal_models import StrategySignalCreate
from quant_desk.advice.service import AdviceService, AdviceStateError
from quant_desk.advice.store import AdviceStore


@pytest.fixture()
def service(tmp_path: Path) -> AdviceService:
    return AdviceService(AdviceStore(tmp_path / "q.sqlite3"))


def _req(symbol: str = "600000") -> AdviceCreate:
    return AdviceCreate(symbol=symbol, market="CN", side="buy", qty=100,
                        price_ref=10.0, stop_loss=9.5, source="web")


def test_two_accounts_do_not_see_each_other(service: AdviceService) -> None:
    a = asyncio.run(service.create(_req("600001"), owner_scope="PERSON", owner_id="1"))
    b = asyncio.run(service.create(_req("600002"), owner_scope="PERSON", owner_id="2"))

    a_items = asyncio.run(service.list(owner_scope="PERSON", owner_id="1"))
    b_items = asyncio.run(service.list(owner_scope="PERSON", owner_id="2"))

    assert [x.id for x in a_items] == [a.id]
    assert [x.id for x in b_items] == [b.id]

    # 不指定归属（引擎内部/运维视角）仍能看到全部，便于排障
    all_items = asyncio.run(service.list())
    assert {x.id for x in all_items} == {a.id, b.id}


def test_legacy_rows_without_owner_id_stay_visible(tmp_path: Path) -> None:
    store = AdviceStore(tmp_path / "q.sqlite3")
    service = AdviceService(store)
    new_one = asyncio.run(service.create(_req("600003"), owner_scope="PERSON", owner_id="1"))

    # 模拟迁移前的行：owner_scope=PERSON，但没有 owner_id
    store._conn.execute(
        "INSERT INTO advice (id, created_at, trade_date, symbol, market, side, qty, "
        "price_ref, stop_loss, position_pct, thesis, confidence, evidence_json, "
        "status, source, owner_scope, owner_id) VALUES "
        "('adv-legacy','2026-01-01T00:00:00','2026-01-01','600004','CN','buy',100,"
        "10.0,9.5,NULL,'legacy','low','{}','proposed','web','PERSON','')"
    )
    store._conn.commit()

    items = asyncio.run(service.list(owner_scope="PERSON", owner_id="1"))
    ids = {x.id for x in items}
    assert new_one.id in ids
    assert "adv-legacy" in ids, "迁移前的无主历史行不能对账号突然不可见"


def test_same_symbol_signals_are_isolated_per_account(service: AdviceService) -> None:
    req = StrategySignalCreate(strategy_id="s1", symbol="600005", market="CN",
                               side="buy", qty=100, reason="r", is_paper=False)
    sig_a = asyncio.run(service.create_signal(req, owner_scope="PERSON", owner_id="1"))
    sig_b = asyncio.run(service.create_signal(req, owner_scope="PERSON", owner_id="2"))

    # 各自无冲突直接转建议：若口径串了，B 会被判定成"同向合并"而不产生建议
    assert sig_a.conflict_status == "converted"
    assert sig_b.conflict_status == "converted"
    assert sig_a.advice_id and sig_b.advice_id
    assert sig_a.advice_id != sig_b.advice_id


def test_decide_is_scoped_to_owner(service: AdviceService) -> None:
    a = asyncio.run(service.create(_req("600006"), owner_scope="PERSON", owner_id="1"))

    with pytest.raises(AdviceStateError):
        asyncio.run(service.decide(a.id, AdviceDecide(decision="reject", reject_reason="too_expensive"),
                                   owner_scope="PERSON", owner_id="2"))

    decided = asyncio.run(service.decide(a.id, AdviceDecide(decision="reject", reject_reason="too_expensive"),
                                         owner_scope="PERSON", owner_id="1"))
    assert decided.status == "rejected"


def test_revise_is_scoped_to_owner(service: AdviceService) -> None:
    """安全(P1)：A 不得按 id 改量 B 的建议（revise 曾漏传 owner 过滤）。"""
    a = asyncio.run(service.create(_req("600008"), owner_scope="PERSON", owner_id="1"))

    with pytest.raises(AdviceStateError):
        asyncio.run(service.revise(a.id, AdviceRevise(qty=200),
                                   owner_scope="PERSON", owner_id="2"))

    # 越权尝试后，B 的原建议仍应保持 proposed（未被置 rejected）
    still = service.store._conn.execute(
        "SELECT status FROM advice WHERE id=?", (a.id,)).fetchone()
    assert still["status"] == "proposed"

    # 归属正确时正常改量
    revised = asyncio.run(service.revise(a.id, AdviceRevise(qty=200),
                                         owner_scope="PERSON", owner_id="1"))
    assert revised.qty == 200


def test_resolve_conflict_is_scoped_to_owner(service: AdviceService) -> None:
    """安全(P1)：A 不得按 id 裁决 B 的冲突信号（resolve_conflict 曾全程裸读裸写）。"""
    req = StrategySignalCreate(strategy_id="s-conflict", symbol="600009", market="CN",
                               side="buy", qty=100, reason="r", is_paper=False)
    # 账号 1 造两条反向信号触发 conflict
    first = asyncio.run(service.create_signal(req, owner_scope="PERSON", owner_id="1"))
    opposite = StrategySignalCreate(strategy_id="s-conflict", symbol="600009", market="CN",
                                    side="sell", qty=100, reason="r", is_paper=False)
    second = asyncio.run(service.create_signal(opposite, owner_scope="PERSON", owner_id="1"))
    conflict_id = second.id if second.conflict_status == "conflict" else first.id
    assert second.conflict_status == "conflict" or first.conflict_status == "conflict"

    with pytest.raises(AdviceStateError):
        asyncio.run(service.resolve_conflict(conflict_id, True,
                                             owner_scope="PERSON", owner_id="2"))

    # 越权尝试后信号仍为 conflict
    still = service.store._conn.execute(
        "SELECT conflict_status FROM strategy_signal WHERE id=?", (conflict_id,)).fetchone()
    assert still["conflict_status"] == "conflict"


def test_auto_executed_signal_is_not_converted(service: AdviceService) -> None:
    """运行实例已成交的信号只留审计记录，不能再生成可二次确认的建议。"""
    req = StrategySignalCreate(strategy_id="s-run", symbol="600010", market="CN",
                               side="buy", qty=100, reason="策略信号已自动执行",
                               is_paper=False, auto_executed=True)
    sig = asyncio.run(service.create_signal(req))
    assert sig.conflict_status == "executed"
    assert not sig.advice_id
    assert asyncio.run(service.list()) == []

    # 已执行信号不参与冲突判定：后续同标的信号按「无冲突」正常转建议
    fresh = StrategySignalCreate(strategy_id="s-run", symbol="600010",
                                 market="CN", side="buy", qty=100, reason="r")
    other = asyncio.run(service.create_signal(fresh))
    assert other.conflict_status == "converted"
    assert other.advice_id


def test_guest_rows_carry_no_owner_id(service: AdviceService) -> None:
    created = asyncio.run(service.create(_req("600007"), owner_scope="GUEST"))
    row = service.store._conn.execute(
        "SELECT owner_scope, owner_id FROM advice WHERE id=?", (created.id,)).fetchone()
    assert row["owner_scope"] == "GUEST"
    assert row["owner_id"] == "", "单机模式的行不该带账号 id"
