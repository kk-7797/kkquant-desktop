"""W2-2：三按钮（确认/改量/拒绝）与拒绝原因码。

锁四件事：
1. reject 必须带原因码，不带直接 422（不能"拒绝但不告诉为什么"）；
2. accept 带原因码 / reject 带 order_client_id 都是动作语义错，须拒绝；
3. 原因码落库并能在台账按 reason 筛出；
4. 改量不原地改 qty——原建议记 rejected(qty_adjusted)，另起一条 proposed 新建议，
   证据里保留 ``revised_from`` 与 ``qty_before``（复盘要能分清是谁改的量）。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from quant_desk.advice import (
    AdviceCreate,
    AdviceDecide,
    AdviceRevise,
    AdviceService,
    AdviceStore,
)


@pytest.fixture
def service(tmp_path: Path) -> AdviceService:
    return AdviceService(AdviceStore(tmp_path / "advice.db"))


def _req(symbol: str = "600519") -> AdviceCreate:
    return AdviceCreate(
        symbol=symbol, market="USHA", side="buy", qty=100,
        price_ref=1700, stop_loss=1600, position_pct=20,
        thesis="均线金叉，回测样本 240", confidence="high",
        evidence={"quote": {"price": 1700, "time": "2026-11-09T09:30:00"}},
    )


def test_reject_requires_reason():
    with pytest.raises(ValidationError):
        AdviceDecide(decision="reject")


def test_accept_must_not_carry_reason():
    with pytest.raises(ValidationError):
        AdviceDecide(decision="accept", reject_reason="too_expensive")


def test_reject_must_not_carry_order_client_id():
    with pytest.raises(ValidationError):
        AdviceDecide(decision="reject", reject_reason="already_bought",
                     order_client_id="ord-1")


async def test_reject_reason_is_persisted(service: AdviceService):
    advice = await service.create(_req(), owner_scope="PERSON")
    updated = await service.decide(
        advice.id, AdviceDecide(decision="reject", reject_reason="too_expensive"))

    assert updated.status == "rejected"
    assert updated.reject_reason == "too_expensive"
    assert updated.decided_at is not None


async def test_list_filters_by_reject_reason(service: AdviceService):
    a1 = await service.create(_req("600519"), owner_scope="PERSON")
    a2 = await service.create(_req("000001"), owner_scope="PERSON")
    a3 = await service.create(_req("600036"), owner_scope="PERSON")
    a4 = await service.create(_req("601318"), owner_scope="PERSON")

    await service.decide(a1.id, AdviceDecide(decision="reject", reject_reason="too_expensive"))
    await service.decide(a2.id, AdviceDecide(decision="reject", reject_reason="too_expensive"))
    await service.decide(a3.id, AdviceDecide(decision="reject", reject_reason="already_bought"))
    await service.decide(a4.id, AdviceDecide(decision="accept"))

    too_expensive = await service.list(
        status="rejected", reject_reason="too_expensive", owner_scope="PERSON")
    assert [a.symbol for a in too_expensive] == ["000001", "600519"] or \
        sorted(a.symbol for a in too_expensive) == ["000001", "600519"]

    already = await service.list(
        status="rejected", reject_reason="already_bought", owner_scope="PERSON")
    assert [a.symbol for a in already] == ["600036"]


async def test_accept_has_no_reject_reason(service: AdviceService):
    advice = await service.create(_req(), owner_scope="PERSON")
    updated = await service.decide(advice.id, AdviceDecide(decision="accept"))
    assert updated.status == "accepted"
    assert updated.reject_reason is None


async def test_revise_keeps_original_and_creates_new_proposed(service: AdviceService):
    advice = await service.create(_req(), owner_scope="PERSON")

    revised = await service.revise(advice.id, AdviceRevise(qty=200), owner_scope="PERSON")

    assert revised.id != advice.id
    assert revised.status == "proposed"
    assert revised.qty == 200
    assert revised.evidence["revised_from"] == advice.id
    assert revised.evidence["qty_before"] == 100
    assert revised.stop_loss == advice.stop_loss

    original = await service.get(advice.id)
    assert original is not None
    assert original.status == "rejected"
    assert original.reject_reason == "qty_adjusted"
    assert original.qty == 100


async def test_revise_can_adjust_stop_loss(service: AdviceService):
    advice = await service.create(_req(), owner_scope="PERSON")
    revised = await service.revise(
        advice.id, AdviceRevise(qty=300, stop_loss=1650), owner_scope="PERSON")
    assert revised.qty == 300
    assert revised.stop_loss == 1650


async def test_revise_rejects_non_proposed(service: AdviceService):
    from quant_desk.advice import AdviceStateError

    advice = await service.create(_req(), owner_scope="PERSON")
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    with pytest.raises(AdviceStateError):
        await service.revise(advice.id, AdviceRevise(qty=200), owner_scope="PERSON")
