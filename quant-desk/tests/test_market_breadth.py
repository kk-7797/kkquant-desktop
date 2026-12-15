"""市场宽度：涨跌分布与成交额榜的解析、信封门禁与落库。"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.clients.public_research import (
    MARKET_BREADTH,
    MARKET_TURNOVER,
    PublicResearchClient,
    parse_market_breadth,
    parse_turnover_rank,
    summarize_breadth,
)
from quant_desk.data.registry import DataRegistry
from quant_desk.data.store import DataStore

BREADTH_PAYLOAD = {"rc": 0, "data": {"qdate": 20261215, "fenbu": [
    {"-11": 3}, {"-1": 1401}, {"-2": 1289}, {"0": 126}, {"1": 767}, {"2": 335},
    {"11": 30},
]}}

TURNOVER_PAYLOAD = [
    {"symbol": "sz300502", "code": "300502", "name": "新易盛", "trade": "186.410",
     "changepercent": 1.403, "amount": 7453815305, "turnoverratio": 3.22,
     "ticktime": "11:30:00"},
    {"symbol": "sh600519", "code": "600519", "name": "贵州茅台", "trade": "1520.0",
     "changepercent": -0.52, "amount": 2100000000, "turnoverratio": 0.31,
     "ticktime": "11:30:00"},
]


def test_parse_breadth_classifies_buckets() -> None:
    items, missing = parse_market_breadth(BREADTH_PAYLOAD)
    assert missing == []
    assert [row["bucket"] for row in items] == sorted(row["bucket"] for row in items)
    kinds = {row["bucket"]: row["kind"] for row in items}
    assert kinds[11] == "limit_up"
    assert kinds[-11] == "limit_down"
    assert kinds[0] == "flat"
    assert kinds[2] == "up"
    assert kinds[-2] == "down"
    assert items[0]["asOf"] == "2026-12-15"


def test_summarize_breadth_folds_limit_buckets_into_updown() -> None:
    items, _ = parse_market_breadth(BREADTH_PAYLOAD)
    summary = summarize_breadth(items)
    assert summary["limitUp"] == 30
    assert summary["limitDown"] == 3
    assert summary["flat"] == 126
    assert summary["up"] == 767 + 335 + 30
    assert summary["down"] == 1401 + 1289 + 3
    assert summary["total"] == summary["up"] + summary["down"] + summary["flat"]
    assert 0 < summary["upShare"] < 1


def test_summarize_breadth_without_rows_gives_none_share() -> None:
    summary = summarize_breadth([])
    assert summary["total"] == 0
    assert summary["upShare"] is None      # 没数据不给 0


def test_parse_breadth_rejects_changed_shape() -> None:
    with pytest.raises(ValueError):
        parse_market_breadth({"rc": 0, "data": {}})
    with pytest.raises(ValueError):
        parse_market_breadth([])


def test_breadth_without_trade_date_is_partial_not_ok() -> None:
    items, missing = parse_market_breadth({"rc": 0, "data": {"fenbu": [{"1": 5}]}})
    assert items and items[0]["asOf"] == ""
    assert missing == ["asOf"]     # 来源没给日期：标 partial，不编一个今天


def test_parse_turnover_sorts_by_amount_and_keeps_yuan() -> None:
    items, missing = parse_turnover_rank(TURNOVER_PAYLOAD, as_of="2026-12-15")
    assert missing == []
    assert [row["symbol"] for row in items] == ["300502", "600519"]
    assert items[0]["amount"] == 7453815305      # 元，不在这一层换「亿」
    assert items[0]["asOf"] == "2026-12-15"
    assert items[0]["tickTime"] == "11:30:00"


def test_parse_turnover_drops_rows_without_code_or_amount() -> None:
    items, _ = parse_turnover_rank([
        {"code": "600519", "name": "茅台", "amount": None},
        {"code": "BAD", "name": "坏行", "amount": 10},
        {"code": "000001", "name": "平安", "amount": 5},
    ], as_of="2026-12-15")
    assert [row["symbol"] for row in items] == ["000001"]


def test_parse_turnover_rejects_non_list() -> None:
    with pytest.raises(ValueError):
        parse_turnover_rank({"data": []})


def test_client_disabled_sends_nothing() -> None:
    calls: list[str] = []

    async def transport(url, params):
        calls.append(url)
        return BREADTH_PAYLOAD

    client = PublicResearchClient(transport, enabled=False)
    fetch = asyncio.run(client.fetch_market_breadth())
    assert fetch.status == "failed"
    assert fetch.errors[0]["class"] == "disabled"
    assert calls == []            # 开关关着一个请求都不发


def test_client_breadth_and_turnover_paths() -> None:
    async def transport(url, params):
        return BREADTH_PAYLOAD if "push2ex" in url else TURNOVER_PAYLOAD

    client = PublicResearchClient(transport, enabled=True)
    breadth = asyncio.run(client.fetch_market_breadth())
    assert breadth.status == "ok"
    assert breadth.capability == MARKET_BREADTH
    assert breadth.symbol == "MARKET"
    rank = asyncio.run(client.fetch_turnover_rank(limit=5))
    assert rank.status == "ok"
    assert rank.capability == MARKET_TURNOVER
    assert len(rank.items) == 2


def test_client_reports_empty_as_empty_not_ok() -> None:
    async def transport(url, params):
        return {"rc": 0, "data": {"fenbu": []}} if "push2ex" in url else []

    client = PublicResearchClient(transport, enabled=True)
    breadth = asyncio.run(client.fetch_market_breadth())
    assert breadth.status == "failed"
    assert breadth.errors[0]["class"] == "empty"
    rank = asyncio.run(client.fetch_turnover_rank())
    assert rank.errors[0]["class"] == "empty"


class FakeResearch:
    """只实现两条市场宽度取数；端点用它验证落库与缓存读取。"""

    def __init__(self) -> None:
        self.breadth_calls = 0
        self.turnover_calls = 0

    async def fetch_market_breadth(self):
        from quant_desk.clients.public_research import ResearchFetch
        self.breadth_calls += 1
        items, _ = parse_market_breadth(BREADTH_PAYLOAD)
        return ResearchFetch(capability=MARKET_BREADTH, symbol="MARKET",
                             status="ok", items=items, source="eastmoney_public")

    async def fetch_turnover_rank(self, *, limit: int = 20):
        from quant_desk.clients.public_research import ResearchFetch
        self.turnover_calls += 1
        items, _ = parse_turnover_rank(TURNOVER_PAYLOAD, as_of="2026-12-15")
        return ResearchFetch(capability=MARKET_TURNOVER, symbol="MARKET",
                             status="ok", items=items[:limit],
                             source="chinastock_public")


def _app(tmp_path: Path, *, enabled: bool = True):
    app = create_app()
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    registry = DataRegistry(tmp_path / "quant_desk.sqlite3", store=store)
    registry.public_sources = enabled      # 端点按注册表上的开关判定 409
    app.state.data_store = store
    app.state.data_registry = registry
    app.state.public_research = FakeResearch()
    return app, store, registry


def test_market_endpoints_require_public_switch(tmp_path: Path) -> None:
    app, store, registry = _app(tmp_path, enabled=False)
    try:
        client = TestClient(app)
        assert client.get("/api/data/market/breadth").status_code == 409
        assert client.get("/api/data/market/turnover").status_code == 409
    finally:
        store.close()
        registry.close()


def test_breadth_endpoint_refresh_persists_then_reads_cache(tmp_path: Path) -> None:
    app, store, registry = _app(tmp_path)
    try:
        client = TestClient(app)
        fresh = client.get("/api/data/market/breadth", params={"refresh": 1}).json()
        assert fresh["cached"] is False
        assert fresh["summary"]["limitUp"] == 30
        assert fresh["written"] == 1
        cached = client.get("/api/data/market/breadth").json()
        assert cached["cached"] is True
        assert cached["summary"] == fresh["summary"]
        assert cached["asOf"] == "2026-12-15"
    finally:
        store.close()
        registry.close()


def test_turnover_endpoint_limits_and_marks_source(tmp_path: Path) -> None:
    app, store, registry = _app(tmp_path)
    try:
        client = TestClient(app)
        body = client.get("/api/data/market/turnover",
                          params={"refresh": 1, "limit": 1}).json()
        assert body["ok"] is True
        assert len(body["items"]) == 1
        assert body["items"][0]["symbol"] == "300502"
        assert "不可拼接" in body["note"]
        cached = client.get("/api/data/market/turnover", params={"limit": 1}).json()
        assert cached["cached"] is True and len(cached["items"]) == 1
    finally:
        store.close()
        registry.close()
