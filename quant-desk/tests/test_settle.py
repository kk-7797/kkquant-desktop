"""T+N 结算任务测试。

结算任务独立于 agent 运行，price_fetcher 用 mock 回调，不依赖真实行情。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from quant_desk.advice import AdviceCreate, AdviceDecide, AdviceService, AdviceStore, SettleTask


@pytest.fixture
async def service(tmp_path: Path) -> AdviceService:
    return AdviceService(AdviceStore(tmp_path / "settle.db"))


def _req(**kw) -> AdviceCreate:
    defaults = dict(symbol="600000", market="USHA", side="buy", qty=100,
                    price_ref=8.0, stop_loss=7.5)
    defaults.update(kw)
    return AdviceCreate(**defaults)


async def _make_executed(service: AdviceService, **kw) -> str:
    advice = await service.create(_req(**kw))
    await service.decide(advice.id, AdviceDecide(decision="accept"))
    await service.mark_executed(advice.id, "gl-test")
    return advice.id


@pytest.mark.asyncio
async def test_settle_executed_advice(service: AdviceService):
    aid = await _make_executed(service)
    # 把 created_at 改到 6 天前，确保过了 T+5
    service.store._conn.execute(
        "UPDATE advice SET created_at=? WHERE id=?",
        ((datetime.now() - timedelta(days=6)).isoformat(timespec="seconds"), aid))
    service.store._conn.commit()

    async def fetcher(symbol, market, horizon):
        return 8.8

    task = SettleTask(service, fetcher)
    results = await task.run(horizon_days=5)
    assert len(results) == 1
    assert results[0].outcome == "win"
    assert results[0].pnl_pct == pytest.approx(10.0, abs=0.01)


@pytest.mark.asyncio
async def test_settle_skips_before_horizon(service: AdviceService):
    await _make_executed(service)
    # created_at 就是今天，T+5 未到

    async def fetcher(symbol, market, horizon):
        return 9.0

    task = SettleTask(service, fetcher)
    results = await task.run(horizon_days=5)
    assert len(results) == 0


@pytest.mark.asyncio
async def test_settle_skips_when_price_unavailable(service: AdviceService):
    aid = await _make_executed(service)
    service.store._conn.execute(
        "UPDATE advice SET created_at=? WHERE id=?",
        ((datetime.now() - timedelta(days=6)).isoformat(timespec="seconds"), aid))
    service.store._conn.commit()

    async def fetcher(symbol, market, horizon):
        return None  # 行情不可得

    task = SettleTask(service, fetcher)
    results = await task.run(horizon_days=5)
    assert len(results) == 0


@pytest.mark.asyncio
async def test_settle_skips_already_settled(service: AdviceService):
    aid = await _make_executed(service)
    service.store._conn.execute(
        "UPDATE advice SET created_at=? WHERE id=?",
        ((datetime.now() - timedelta(days=6)).isoformat(timespec="seconds"), aid))
    service.store._conn.commit()

    call_count = 0

    async def fetcher(symbol, market, horizon):
        nonlocal call_count
        call_count += 1
        return 8.8

    task = SettleTask(service, fetcher)
    await task.run(horizon_days=5)
    assert call_count == 1
    await task.run(horizon_days=5)  # 第二次不应再调 fetcher
    assert call_count == 1


@pytest.mark.asyncio
async def test_settle_rejected_advice(service: AdviceService):
    advice = await service.create(_req())
    await service.decide(advice.id, AdviceDecide(decision="reject", reject_reason="disagree_logic"))
    service.store._conn.execute(
        "UPDATE advice SET created_at=? WHERE id=?",
        ((datetime.now() - timedelta(days=6)).isoformat(timespec="seconds"), advice.id))
    service.store._conn.commit()

    async def fetcher(symbol, market, horizon):
        return 9.0

    task = SettleTask(service, fetcher)
    results = await task.run_rejected(horizon_days=5)
    assert len(results) == 1
    assert results[0].outcome == "win"


@pytest.mark.asyncio
async def test_settle_fetcher_exception_skips_advice(service: AdviceService):
    aid = await _make_executed(service)
    service.store._conn.execute(
        "UPDATE advice SET created_at=? WHERE id=?",
        ((datetime.now() - timedelta(days=6)).isoformat(timespec="seconds"), aid))
    service.store._conn.commit()

    async def fetcher(symbol, market, horizon):
        raise RuntimeError("行情挂了")

    task = SettleTask(service, fetcher)
    results = await task.run(horizon_days=5)
    assert len(results) == 0  # 异常被捕获，跳过
