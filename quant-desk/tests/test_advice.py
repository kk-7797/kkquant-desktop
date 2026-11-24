"""建议台账测试：存储层 + 状态机 + 结算 + 统计。

建议台账是信任阶梯的数据引擎，状态机错误 = 信任解锁条件失真 = 误升信任等级。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from quant_desk.advice import (
    AdviceCreate,
    AdviceDecide,
    AdviceService,
    AdviceStateError,
    AdviceStore,
    AlertCreate,
)


@pytest.fixture
async def service(tmp_path: Path) -> AdviceService:
    store = AdviceStore(tmp_path / "test.db")
    return AdviceService(store)


def _create_req(**kw) -> AdviceCreate:
    defaults = dict(symbol="600000", market="USHA", side="buy", qty=100,
                    price_ref=8.5, stop_loss=8.3, thesis="测试建议",
                    confidence="medium", evidence={"backtest": 12.4})
    defaults.update(kw)
    return AdviceCreate(**defaults)


# --- 创建与查询 -----------------------------------------------------------

@pytest.mark.asyncio
async def test_create_returns_advice_with_id(service: AdviceService):
    advice = await service.create(_create_req())
    assert advice.id.startswith("adv-")
    assert advice.status == "proposed"
    assert advice.symbol == "600000"
    assert advice.side == "buy"


@pytest.mark.asyncio
async def test_get_nonexistent_returns_none(service: AdviceService):
    assert await service.get("adv-nope") is None


@pytest.mark.asyncio
async def test_list_filters_by_status(service: AdviceService):
    a1 = await service.create(_create_req())
    a2 = await service.create(_create_req(symbol="000001"))
    await service.decide(a1.id, AdviceDecide(decision="accept"))
    proposed = await service.list(status="proposed")
    accepted = await service.list(status="accepted")
    assert len(proposed) == 1 and proposed[0].id == a2.id
    assert len(accepted) == 1 and accepted[0].id == a1.id


@pytest.mark.asyncio
async def test_list_filters_by_symbol(service: AdviceService):
    await service.create(_create_req(symbol="600000"))
    await service.create(_create_req(symbol="000001"))
    rows = await service.list(symbol="600000")
    assert len(rows) == 1


# --- 状态机 ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_decide_accept_transitions_to_accepted(service: AdviceService):
    advice = await service.create(_create_req())
    result = await service.decide(advice.id, AdviceDecide(decision="accept"))
    assert result.status == "accepted"
    assert result.decided_at is not None


@pytest.mark.asyncio
async def test_decide_reject_transitions_to_rejected(service: AdviceService):
    advice = await service.create(_create_req())
    result = await service.decide(advice.id, AdviceDecide(decision="reject", reject_reason="disagree_logic"))
    assert result.status == "rejected"


@pytest.mark.asyncio
async def test_decide_on_non_proposed_raises(service: AdviceService):
    advice = await service.create(_create_req())
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    with pytest.raises(AdviceStateError, match="只能从 proposed"):
        await service.decide(advice.id, AdviceDecide(decision="reject", reject_reason="disagree_logic"))


@pytest.mark.asyncio
async def test_decide_nonexistent_raises(service: AdviceService):
    with pytest.raises(AdviceStateError, match="不存在"):
        await service.decide("adv-nope", AdviceDecide(decision="accept"))


@pytest.mark.asyncio
async def test_mark_executed_transitions_accepted_to_executed(service: AdviceService):
    advice = await service.create(_create_req())
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    result = await service.mark_executed(advice.id, "gl-test-id")
    assert result.status == "executed"
    assert result.order_client_id == "gl-test-id"


@pytest.mark.asyncio
async def test_mark_executed_on_proposed_raises(service: AdviceService):
    advice = await service.create(_create_req())
    with pytest.raises(AdviceStateError, match="只能从 accepted"):
        await service.mark_executed(advice.id, "gl-test")


@pytest.mark.asyncio
async def test_expire_stale_marks_old_proposed(service: AdviceService):
    advice = await service.create(_create_req())
    # 手动改 trade_date 为昨天
    service.store._conn.execute(
        "UPDATE advice SET trade_date=? WHERE id=?",
        ((datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d"), advice.id))
    service.store._conn.commit()
    n = await service.expire_stale()
    assert n == 1
    updated = await service.get(advice.id)
    assert updated.status == "expired"


# --- 结算 -----------------------------------------------------------------

@pytest.mark.asyncio
async def test_settle_buy_win(service: AdviceService):
    advice = await service.create(_create_req(side="buy", price_ref=8.0))
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    await service.mark_executed(advice.id, "gl-test")
    outcome = await service.settle(advice.id, horizon_days=5, price_at_settle=8.8)
    assert outcome.pnl_pct == pytest.approx(10.0, abs=0.01)
    assert outcome.outcome == "win"
    assert not outcome.hit_stop


@pytest.mark.asyncio
async def test_settle_buy_loss_with_stop_hit(service: AdviceService):
    advice = await service.create(_create_req(side="buy", price_ref=8.0, stop_loss=7.5))
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    await service.mark_executed(advice.id, "gl-test")
    outcome = await service.settle(advice.id, horizon_days=5, price_at_settle=7.0)
    assert outcome.outcome == "loss"
    assert outcome.hit_stop


@pytest.mark.asyncio
async def test_settle_sell_win(service: AdviceService):
    advice = await service.create(_create_req(side="sell", price_ref=10.0))
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    await service.mark_executed(advice.id, "gl-test")
    outcome = await service.settle(advice.id, horizon_days=5, price_at_settle=9.0)
    assert outcome.pnl_pct == pytest.approx(10.0, abs=0.01)
    assert outcome.outcome == "win"


@pytest.mark.asyncio
async def test_settle_flat_when_price_unchanged(service: AdviceService):
    advice = await service.create(_create_req(price_ref=8.0))
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    await service.mark_executed(advice.id, "gl-test")
    outcome = await service.settle(advice.id, horizon_days=1, price_at_settle=8.0)
    assert outcome.outcome == "flat"
    assert outcome.pnl_pct == 0.0


@pytest.mark.asyncio
async def test_settle_on_proposed_raises(service: AdviceService):
    advice = await service.create(_create_req())
    with pytest.raises(AdviceStateError, match="可结算"):
        await service.settle(advice.id, 5, 9.0)


@pytest.mark.asyncio
async def test_settle_rejected_allowed_for_counterfactual(service: AdviceService):
    """rejected 的建议也允许结算——回答「如果听 AI 的会怎样」。"""
    advice = await service.create(_create_req(price_ref=8.0))
    await service.decide(advice.id, AdviceDecide(decision="reject", reject_reason="disagree_logic"))
    outcome = await service.settle(advice.id, horizon_days=5, price_at_settle=9.0)
    assert outcome.outcome == "win"


@pytest.mark.asyncio
async def test_get_outcome_returns_none_if_not_settled(service: AdviceService):
    advice = await service.create(_create_req())
    assert await service.get_outcome(advice.id) is None


@pytest.mark.asyncio
async def test_outcomes_for_only_returns_settled_ids(service: AdviceService):
    """台账列表的结算列：没结算的条目不能出现在映射里（前端据此显示"待结算"）。"""
    a1 = await service.create(_create_req(price_ref=8.0))
    a2 = await service.create(_create_req(price_ref=8.0))
    await service.decide(a1.id, AdviceDecide(decision="accept"))
    await service.mark_executed(a1.id, "gl-1")
    await service.settle(a1.id, 5, 8.8)

    found = await service.outcomes_for([a1.id, a2.id])
    assert set(found) == {a1.id}
    assert found[a1.id].outcome == "win"
    assert await service.outcomes_for([]) == {}


# --- 统计 -----------------------------------------------------------------

@pytest.mark.asyncio
async def test_stats_counts_correctly(service: AdviceService):
    a1 = await service.create(_create_req(price_ref=8.0))
    a2 = await service.create(_create_req(price_ref=10.0))
    await service.create(_create_req(price_ref=8.0))
    await service.decide(a1.id, AdviceDecide(decision="accept"))
    await service.mark_executed(a1.id, "gl-1")
    await service.settle(a1.id, 5, 8.8)
    await service.decide(a2.id, AdviceDecide(decision="reject", reject_reason="disagree_logic"))
    # a3 stays proposed
    stats = await service.stats("week")
    assert stats.total == 3
    assert stats.accepted == 1  # executed counts as accepted
    assert stats.rejected == 1
    assert stats.settled == 1
    assert stats.win_rate == 100.0


# --- 告警 -----------------------------------------------------------------

@pytest.mark.asyncio
async def test_alert_create_and_list(service: AdviceService):
    alert = await service.create_alert(AlertCreate(
        rule_id="rule-001", symbol="600000", level="P0",
        message="止损触发"))
    assert alert.id.startswith("alt-")
    assert alert.level == "P0"
    alerts = await service.list_alerts(level="P0")
    assert len(alerts) == 1


@pytest.mark.asyncio
async def test_alert_ack(service: AdviceService):
    alert = await service.create_alert(AlertCreate(
        rule_id="rule-001", message="test"))
    ok = await service.ack_alert(alert.id)
    assert ok
    acked = await service.list_alerts(acked=True)
    assert len(acked) == 1
    unacked = await service.list_alerts(acked=False)
    assert len(unacked) == 0


@pytest.mark.asyncio
async def test_alert_ack_all_archives_only_unacked(service: AdviceService):
    """一次性归档：只补 ack_at、不删记录；已确认的不会被重复计数。"""
    alerts = [
        await service.create_alert(AlertCreate(rule_id=f"rule-{i}", message=f"a{i}"))
        for i in range(3)
    ]
    assert await service.ack_alert(alerts[0].id)

    n = await service.ack_all_alerts()

    assert n == 2                       # 只归档当时仍两个未确认的
    assert len(await service.list_alerts(acked=False)) == 0
    assert len(await service.list_alerts()) == 3   # 记录仍在，可回看
    # 重复调用不产生额外确认
    assert await service.ack_all_alerts() == 0


# --- 持久化 ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_alert_ack_group_archives_all_duplicates(service: AdviceService):
    """折叠事件的确认必须整组归档：只 ack 最新一条，其余行会让事件"复活"。"""
    first = await service.create_alert(AlertCreate(
        rule_id="rule-g", symbol="600000", level="P0", message="受控端 离线"))
    # 把首条推到 10 分钟前，绕过 create_alert 的 5 分钟去重窗口，制造同规则重复
    old = (datetime.now() - timedelta(minutes=10)).isoformat(timespec="seconds")
    service.store._conn.execute(
        "UPDATE alert SET triggered_at=? WHERE id=?", (old, first.id))
    service.store._conn.commit()
    await service.create_alert(AlertCreate(
        rule_id="rule-g", symbol="600000", level="P0", message="受控端 离线"))
    # 同规则但不同标的的未确认告警不能被误伤
    await service.create_alert(AlertCreate(
        rule_id="rule-g", symbol="000001", level="P0", message="别的标的"))

    n = await service.ack_alerts_group(rule_id="rule-g", symbol="600000", level="P0")

    assert n == 2
    unacked = await service.list_alerts(acked=False)
    assert len(unacked) == 1
    assert unacked[0].symbol == "000001"
    assert len(await service.list_alerts()) == 3   # 只写 ack_at，记录不删


@pytest.mark.asyncio
async def test_persistence_across_reopen(tmp_path: Path):
    store1 = AdviceStore(tmp_path / "persist.db")
    svc1 = AdviceService(store1)
    advice = await svc1.create(_create_req())
    store1.close()

    store2 = AdviceStore(tmp_path / "persist.db")
    svc2 = AdviceService(store2)
    loaded = await svc2.get(advice.id)
    assert loaded is not None
    assert loaded.symbol == "600000"
    store2.close()
