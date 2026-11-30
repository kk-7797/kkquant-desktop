"""P2 取数路由：本地优先、写穿、断网回退与不一致事件。"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from quant_desk.backtest import run_backtest
from quant_desk.clients.market import MarketUnavailable
from quant_desk.data.resolver import DataResolver
from quant_desk.data.store import DataStore


def _rows(n: int = 10, base: float = 10.0) -> list[dict]:
    start = date(2026, 1, 1)
    return [{
        "date": (start + timedelta(days=i)).isoformat(), "open": base + i,
        "high": base + i + 1, "low": base + i - 1, "close": base + i,
        "volume": 1000 + i, "amount": 20000 + i,
    } for i in range(n)]


class FakeMarket:
    def __init__(self, rows: list[dict] | None = None,
                 error: Exception | None = None) -> None:
        self.rows = rows or []
        self.error = error
        self.calls = 0

    async def klines(self, market: str, code: str, **kw):
        self.calls += 1
        if self.error is not None:
            raise self.error
        count = int(kw.get("count") or len(self.rows))
        return "fqgate", self.rows[-count:]


def _resolver(tmp_path: Path, market: FakeMarket) -> tuple[DataStore, DataResolver]:
    store = DataStore(tmp_path / "q.sqlite3")
    return store, DataResolver(store, market)


@pytest.mark.asyncio
async def test_local_store_satisfies_backtest_without_network(tmp_path: Path) -> None:
    store, resolver = _resolver(tmp_path, FakeMarket(_rows(100)))
    try:
        store.upsert_bars("600519", _rows(10), source="fqgate")
        market = resolver.market
        res = await resolver.resolve_bars("USHA", "600519", count=5)
        assert res.source == "local_store"
        assert res.quality["cached"] is True
        assert len(res.rows) == 5
        assert market.calls == 0
    finally:
        store.close()


@pytest.mark.asyncio
async def test_market_hit_writes_through_for_offline_rerun(tmp_path: Path) -> None:
    market = FakeMarket(_rows(50))
    store, resolver = _resolver(tmp_path, market)
    try:
        first = await resolver.resolve_bars("USHA", "600519", count=10)
        assert first.source == "fqgate"
        assert store.has_enough("600519", 10)
        # 断网：同一个内存仓再解析，够了就不再打网关
        market.error = MarketUnavailable("FQGate 未启动")
        second = await resolver.resolve_bars("USHA", "600519", count=10)
        assert second.source == "local_store"
        assert second.rows[-1]["date"] == first.rows[-1]["date"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_gateway_failure_falls_back_to_partial_cache_with_event(
        tmp_path: Path) -> None:
    store, resolver = _resolver(tmp_path, FakeMarket(error=MarketUnavailable("down")))
    try:
        store.upsert_bars("600519", _rows(5), source="fqgate")
        res = await resolver.resolve_bars("USHA", "600519", count=20)
        assert res.source == "local_store_fallback"
        assert res.degraded is True
        assert len(res.rows) == 5
        events = store.quality_events()
        assert events[0]["kind"] == "degraded"
        assert store.gaps()[0]["reason"].startswith("history_shortfall")
    finally:
        store.close()


@pytest.mark.asyncio
async def test_live_mode_never_falls_back_to_stale_cache(tmp_path: Path) -> None:
    """实盘/模拟宁可不可用，也不拿缓存旧价出信号。"""
    store, resolver = _resolver(tmp_path, FakeMarket(error=MarketUnavailable("down")))
    try:
        store.upsert_bars("600519", _rows(20), source="fqgate")
        with pytest.raises(MarketUnavailable):
            await resolver.resolve_bars("USHA", "600519", count=10, mode="live")
    finally:
        store.close()


@pytest.mark.asyncio
async def test_gateway_failure_without_cache_raises(tmp_path: Path) -> None:
    store, resolver = _resolver(tmp_path, FakeMarket(error=MarketUnavailable("down")))
    try:
        with pytest.raises(MarketUnavailable):
            await resolver.resolve_bars("USHA", "600519", count=10)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_price_mismatch_records_inconsistent_but_returns_fresh(
        tmp_path: Path) -> None:
    fresh = _rows(10)
    market = FakeMarket(fresh)
    store, resolver = _resolver(tmp_path, market)
    try:
        old = _rows(2)
        old[0]["close"] = 9.0  # 与网关 10.0 差 10%，远超 0.1% 容差
        store.upsert_bars("600519", old, source="fqgate")
        res = await resolver.resolve_bars("USHA", "600519", count=10)
        assert res.source == "fqgate"
        assert res.rows[0]["close"] == 10.0
        events = store.quality_events()
        assert events[0]["kind"] == "inconsistent"
        assert events[0]["detail"]["samples"][0]["fields"] == ["close"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sync_bars_preheats_cache(tmp_path: Path) -> None:
    market = FakeMarket(_rows(100))
    store, resolver = _resolver(tmp_path, market)
    try:
        item = await resolver.sync_bars("USHA", "600519", count=50)
        assert item["written"] == 50
        assert store.summary()["symbols"] == 1
        assert store.bars("600519", count=1)[0]["date"] == "2026-04-10"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_offline_rerun_matches_online_backtest_exactly(tmp_path: Path) -> None:
    """G4：同一批日线，联网首跑与断网读本地仓的回测结果逐位一致。"""
    market = FakeMarket(_rows(120))
    store, resolver = _resolver(tmp_path, market)
    try:
        online = await resolver.resolve_bars("USHA", "600519", count=60)
        market.error = MarketUnavailable("断网")
        offline = await resolver.resolve_bars("USHA", "600519", count=60)
        assert online.source == "fqgate"
        assert offline.source == "local_store"
        assert online.rows == offline.rows

        first = run_backtest(online.rows, strategy="sma_cross", fast=5, slow=20)
        second = run_backtest(offline.rows, strategy="sma_cross", fast=5, slow=20)
        assert {k: v for k, v in first.items() if k != "fills"} == {
            k: v for k, v in second.items() if k != "fills"}
    finally:
        store.close()
