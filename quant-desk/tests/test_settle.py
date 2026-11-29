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

    async def fetcher(symbol, market, settle_date):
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

    async def fetcher(symbol, market, settle_date):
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

    async def fetcher(symbol, market, settle_date):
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

    async def fetcher(symbol, market, settle_date):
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

    async def fetcher(symbol, market, settle_date):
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

    async def fetcher(symbol, market, settle_date):
        raise RuntimeError("行情挂了")

    task = SettleTask(service, fetcher)
    results = await task.run(horizon_days=5)
    assert len(results) == 0  # 异常被捕获，跳过


@pytest.mark.asyncio
async def test_settle_uses_settle_date_not_today(service: AdviceService):
    """取价方拿到的是「创建日 + N 天」那天，不是最新一天。

    任务停摆几天后补结算时，用最新价结旧建议会把「当时的结论」按现在的行情记账。
    """
    aid = await _make_executed(service)
    created = datetime.now() - timedelta(days=6)
    service.store._conn.execute(
        "UPDATE advice SET created_at=? WHERE id=?",
        (created.isoformat(timespec="seconds"), aid))
    service.store._conn.commit()

    seen: list = []

    async def fetcher(symbol, market, settle_date):
        seen.append(settle_date)
        return 8.8

    await SettleTask(service, fetcher).run(horizon_days=5)
    assert seen == [created.date() + timedelta(days=5)]


@pytest.mark.asyncio
async def test_settle_waits_until_settle_day_is_closed(service: AdviceService):
    """结算日当天不结：那时日 K 还没收盘，取到的「收盘价」可能是盘中价。"""
    await _make_executed(service)
    seen: list = []

    async def fetcher(symbol, market, settle_date):
        seen.append(settle_date)
        return 8.8

    await SettleTask(service, fetcher).run(horizon_days=0)  # settle_date = 今天
    assert seen == []


@pytest.mark.asyncio
async def test_settle_price_picks_bar_on_settle_date():
    """结算价取 settle_date 当天收盘；当天无 bar（节假日）取其后的第一根。"""
    from datetime import date

    from quant_desk.api.app import _settle_price_from_market

    class FakeMarket:
        def __init__(self, rows):
            self.rows = rows
            self.calls = []

        async def klines(self, market, code, **kw):
            self.calls.append((market, code, kw))
            if isinstance(self.rows, Exception):
                raise self.rows
            return "test", self.rows

    rows = [
        {"date": "2026-11-20", "close": 10.0},
        {"date": "2026-11-23", "close": 11.0},   # 21/22 周末
        {"date": "2026-11-24", "close": 12.0},
    ]
    market = FakeMarket(rows)
    assert await _settle_price_from_market(
        market, "600519", "USHA", date(2026, 11, 21)) == 11.0
    assert await _settle_price_from_market(
        market, "600519", "USHA", date(2026, 11, 24)) == 12.0
    # 窗口里第一根 bar 已经晚于结算日：算不准就不算
    assert await _settle_price_from_market(
        market, "600519", "USHA", date(2026, 11, 2)) is None
    # 行情不可用：跳过，不抛
    assert await _settle_price_from_market(
        FakeMarket(RuntimeError("FQGate 不可用")),
        "600519", "USHA", date(2026, 11, 24)) is None
    # 纯数字标的也要能推市场码
    assert market.calls[0][0] == "USHA" and market.calls[0][1] == "600519"
