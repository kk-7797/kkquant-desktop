"""数据能力 API：不跑 lifespan，直接给 app.state 注入假网关与临时库。"""
from __future__ import annotations

import asyncio
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.clients.public_research import ResearchFetch
from quant_desk.core import make_backtest_service
from quant_desk.data.importer import FileImporter
from quant_desk.data.registry import DataRegistry
from quant_desk.data.resolver import DataResolver
from quant_desk.data.store import DataStore


class OkGateway:
    """最小可用网关：只验证 API 接线，形状与 test_data_probe.OkClient 一致。"""

    async def health(self):
        return {"connected": True}

    async def quote(self, symbols):
        if any(s.startswith("USZA") for s in symbols) and \
                any(s.startswith("USHA") for s in symbols):
            raise RuntimeError("HTTP 400 请求内容不完整：market 分组不一致")
        return {"code": 0, "data": {"records": [[{"6": 9.8, "10": 10.2}]]}}

    async def klines(self, market, code, count=5, interval="day"):
        return [{"date": "2026-11-27", "open": 10, "high": 10.5,
                 "low": 9.9, "close": 10.2, "volume": 1000}]

    async def depth(self, symbols):
        return {"code": 0, "data": {"records": [[{"bid": 10.1}]]}}

    async def tick(self, market, code):
        return {"code": 0, "data": {"records": [[{"time": "09:30", "price": 10.1}]]}}

    async def corporate_action(self, market, code):
        return {"code": 0, "data": {"records": []}}

    async def intraday(self, market, code):
        return {"code": 0, "data": {"records": [[{"time": "09:31", "price": 10.1}]]}}

    async def trading_days(self, start, end):
        return {"code": 0, "data": {"records": [{"date": "2026-11-27"}]}}

    async def stock_cn(self, limit=5, offset=0):
        return {"code": 0, "data": {"records": [{"5": "USHA600519"}]}}

    async def trading_status(self, market, code):
        return {"code": 0, "data": {"status": "open"}}


@pytest.fixture()
def api(tmp_path: Path):
    app = create_app()
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    registry = DataRegistry(tmp_path / "quant_desk.sqlite3", store=store)
    app.state.data_registry = registry
    app.state.data_store = store
    app.state.data_resolver = DataResolver(store, OkGateway())
    app.state.data_importer = FileImporter(store)
    app.state.data_import_lock = asyncio.Lock()
    app.state.fqgate = OkGateway()
    app.state.data_probe_lock = asyncio.Lock()
    # 不跑 lifespan 时也要有回测句柄（生产环境在 lifespan 里建）
    app.state.backtest = make_backtest_service()
    client = TestClient(app)
    try:
        yield client, registry
    finally:
        store.close()
        registry.close()


def test_capabilities_without_probe_is_honest(api) -> None:
    client, _ = api
    res = client.get("/api/data/capabilities")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    # 板块成分 2026-12-14 起不再算「后续」，进入矩阵：默认开关关着 → unconfigured
    # 涨跌分布 / 成交额榜 2026-12-15 起进矩阵（同样默认关着）
    assert body["summary"]["total"] == 19
    assert body["summary"]["ok"] == 0
    ids = {item["id"] for item in body["capabilities"]}
    assert {"bar.daily", "quote.snapshot", "sector.member",
            "market.breadth", "market.turnover"} <= ids
    sector = next(item for item in body["capabilities"] if item["id"] == "sector.member")
    assert sector["planned"] is False
    assert sector["status"] == "unconfigured"
    # 能取数 ≠ 哪个模式都能用：板块成分只在模拟/实盘当标的池，回测不投递
    assert sector["runtimeDelivered"] is True
    assert sector["runtimeModes"] == ["sim", "live"]
    flags = {item["id"]: item["runtimeDelivered"] for item in body["capabilities"]}
    assert flags["bar.daily"] is True
    assert flags["universe.cn"] is True      # 回测/模拟的横截面白名单
    assert flags["fundamental.report"] is False
    modes = {item["id"]: item["runtimeModes"] for item in body["capabilities"]}
    assert modes["bar.daily"] == ["backtest", "sim", "live"]
    assert modes["fundamental.report"] == []


def test_refresh_runs_probe_and_fills_matrix(api) -> None:
    client, registry = api
    res = client.get("/api/data/capabilities?refresh=1")
    assert res.status_code == 200
    body = res.json()
    assert body["probeError"] == ""
    assert body["lastProbe"]["total"] == 12
    assert body["summary"]["ok"] >= 7
    daily = [i for i in body["capabilities"] if i["id"] == "bar.daily"][0]
    assert daily["status"] == "ok"
    assert registry.recent_run("fqgate") is not None


def test_post_probe_returns_run_and_forces_fresh_run(api) -> None:
    client, _ = api
    first = client.post("/api/data/probe", json={"providers": ["fqgate"]})
    assert first.status_code == 200
    second = client.post("/api/data/probe", json={"providers": ["fqgate"]})
    assert second.status_code == 200
    assert first.json()["run"]["id"] != second.json()["run"]["id"]


def test_unknown_provider_is_rejected(api) -> None:
    client, _ = api
    res = client.post("/api/data/probe", json={"providers": ["wind"]})
    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail["code"] == "PROVIDER_NOT_PROBEABLE"
    assert detail["detail"]["supported"] == ["fqgate", "kkdate_research", "public_research"]


def test_providers_endpoint_lists_declared_and_planned(api) -> None:
    client, _ = api
    body = client.get("/api/data/providers").json()
    by_id = {p["id"]: p for p in body["providers"]}
    assert "bar.daily" in by_id["fqgate"]["capabilities"]
    # P2 起本地仓已落地日线；P3b 起派生能力也由本地仓投递；
    # 2026-11-30 起复权因子也真投递（导入除权除息后派生），不再是 planned
    assert by_id["local_store"]["capabilities"] == [
        "bar.daily",
        "limit.pool",
        "profile.security",
        "adj.factor",
        "universe.cn",
    ]
    assert by_id["local_store"]["planned"] == ["bar.minute"]


def test_store_overview_starts_empty(api) -> None:
    client, _ = api
    body = client.get("/api/data/store").json()
    assert body["ok"] is True
    assert body["summary"]["symbols"] == 0
    assert body["coverage"] == []
    assert body["derived"]["rows"] == 0
    # 复权因子是独立表，必须单独返回，否则前端「本地数据仓」看不到
    assert body["adjFactors"]["rows"] == 0


def test_sync_writes_local_store_and_is_visible(api) -> None:
    client, _ = api
    res = client.post("/api/data/store/sync",
                      json={"symbols": ["USHA600519"], "count": 60})
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["results"][0]["written"] == 1
    overview = client.get("/api/data/store").json()
    assert overview["summary"]["symbols"] == 1
    assert overview["coverage"][0]["symbol"] == "USHA600519"


def test_sync_auto_derives_limit_pool_incrementally(api) -> None:
    client, registry = api
    registry.store.upsert_bars("600519", [
        {"date": "2026-11-26", "open": 10, "high": 10.2, "low": 9.9,
         "close": 10.1, "volume": 1000},
        {"date": "2026-11-28", "open": 10.1, "high": 10.3, "low": 10,
         "close": 10.2, "volume": 1100},
    ], adjust="none", source="fqgate")
    first = client.post("/api/data/store/sync",
                        json={"symbols": ["USHA600519"], "count": 60})
    assert first.status_code == 200
    body = first.json()
    assert body["derive"]["ok"] is True
    assert body["derive"]["written"] == 3
    assert body["derive"]["asOf"] == "2026-11-28"
    assert client.get("/api/data/store").json()["derived"]["rows"] == 3

    again = client.post("/api/data/store/sync",
                        json={"symbols": ["USHA600519"], "count": 60})
    second = again.json()["derive"]
    assert second["ok"] is True
    assert second["written"] == 0
    assert second["skipped"] == 3


def test_sync_rejects_bad_symbol_batch(api) -> None:
    client, _ = api
    assert client.post("/api/data/store/sync",
                       json={"symbols": []}).status_code == 422
    body = client.post("/api/data/store/sync",
                       json={"symbols": ["BAD"]}).json()
    assert body["results"][0]["ok"] is False


def test_quality_events_endpoint_returns_lists(api) -> None:
    client, _ = api
    body = client.get("/api/data/quality/events").json()
    assert body["ok"] is True
    assert body["events"] == []
    assert body["gaps"] == []


def test_backtest_can_run_from_local_store_with_gateway_down(api) -> None:
    """/api/backtest 走本地仓时，网关不可用也应能出报告。"""
    client, _ = api
    store = client.app.state.data_store
    start = date(2025, 1, 1)
    rows = [{
        "date": (start + timedelta(days=i)).isoformat(),
        "open": 10 + i * 0.01, "high": 10.2 + i * 0.01,
        "low": 9.8 + i * 0.01, "close": 10.1 + i * 0.01,
        "volume": 1000 + i, "amount": 20000 + i,
    } for i in range(300)]
    store.upsert_bars("600519", rows, adjust="forward", source="fqgate")

    class Down:
        async def klines(self, *a, **kw):
            raise AssertionError("本地仓够数时不应该打网关")

    client.app.state.data_resolver.market = Down()
    res = client.post("/api/backtest", json={
        "market": "USHA", "code": "600519", "strategy": "sma_cross",
        "count": 250, "adjust": "forward",
    })
    assert res.status_code == 200, res.text
    assert res.json().get("bars") or res.json().get("status") != "failed"


def test_cost_drag_endpoint_returns_measured_and_estimated(api) -> None:
    """佣金对照：真扣的佣金给差值，印花税/滑点单列（估算、未进净值）。"""
    client, _ = api
    store = client.app.state.data_store
    start = date(2025, 1, 1)
    rows = [{
        "date": (start + timedelta(days=i)).isoformat(),
        "open": 10 + (i % 7) * 0.02, "high": 10.3 + (i % 7) * 0.02,
        "low": 9.7 + (i % 7) * 0.02, "close": 10 + ((i * 3) % 11) * 0.02,
        "volume": 1000 + i, "amount": 20000 + i,
    } for i in range(300)]
    store.upsert_bars("600519", rows, adjust="forward", source="fqgate")

    res = client.post("/api/backtest/cost-drag", json={
        "market": "USHA", "code": "600519", "strategy": "sma_cross",
        "count": 250, "adjust": "forward", "commission": 0.001,
    })
    assert res.status_code == 200, res.text
    body = res.json()
    assert "error" not in body
    assert body["cost_free"]["fee"] == 0.0
    assert body["commission_drag"]["return_pct"] >= 0
    assert body["estimated_only"]["total"] >= 0
    assert "佣金" in body["note"]


def test_file_import_specs_and_roundtrip(api, tmp_path: Path) -> None:
    """P2b：预览不落库，确认后落库，记录可查、可删。"""
    client, _ = api
    specs = client.get("/api/data/import/specs").json()
    assert specs["ok"] is True
    ids = {c["capability"] for c in specs["capabilities"]}
    assert {"fundamental.report", "sector.member"} <= ids

    csv = tmp_path / "fund.csv"
    csv.write_text(
        "证券代码,报告期,营业收入,净利润,ROE\n"
        "600519,2025-09-30,1000.5,500.2,21.3\n"
        "000001.SZ,2025-09-30,800,300,10.1\n",
        encoding="utf-8-sig")

    preview = client.post("/api/data/import/preview", json={
        "path": str(csv), "capability": "fundamental.report",
    }).json()
    assert preview["ok"] is True
    assert preview["preview"]["validRows"] == 2
    assert preview["preview"]["mapping"]["symbol"] == "证券代码"
    assert preview["preview"]["mapping"]["report_period"] == "报告期"
    assert client.get("/api/data/import/datasets").json()["summary"]["datasets"] == 0

    imported = client.post("/api/data/import", json={
        "path": str(csv), "capability": "fundamental.report", "name": "三季报",
    })
    assert imported.status_code == 200, imported.text
    dataset = imported.json()["dataset"]
    assert dataset["rowCount"] == 2
    assert dataset["symbolCount"] == 2
    assert dataset["startDate"] == "2025-09-30"

    listed = client.get("/api/data/import/datasets").json()
    assert listed["summary"]["datasets"] == 1
    records = client.get(
        f"/api/data/import/datasets/{dataset['id']}/records").json()
    assert records["records"][0]["symbol"] == "USHA600519"
    assert records["records"][0]["payload"]["revenue"] == 1000.5

    deleted = client.delete(f"/api/data/import/datasets/{dataset['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/data/import/datasets").json()["datasets"] == []


def test_file_import_rejects_missing_required_column(api, tmp_path: Path) -> None:
    client, _ = api
    csv = tmp_path / "bad.csv"
    csv.write_text("证券代码,营业收入\n600519,100\n", encoding="utf-8-sig")
    preview = client.post("/api/data/import/preview", json={
        "path": str(csv), "capability": "fundamental.report",
    }).json()
    assert preview["ok"] is False
    assert "报告期" in preview["preview"]["errors"][0]["message"]

    res = client.post("/api/data/import", json={
        "path": str(csv), "capability": "fundamental.report",
    })
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "FILE_VALIDATION_FAILED"


def test_file_import_rejects_unsupported_capability(api, tmp_path: Path) -> None:
    client, _ = api
    csv = tmp_path / "x.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8-sig")
    res = client.post("/api/data/import/preview", json={
        "path": str(csv), "capability": "bar.daily",
    })
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "FILE_IMPORT_UNSUPPORTED_CAPABILITY"


def test_derive_limit_pool_from_local_store(api) -> None:
    client, _ = api
    store = client.app.state.data_store
    store.upsert_bars("600519", [
        {"date": "2026-11-27", "open": 10, "high": 10.2, "low": 9.9,
         "close": 10, "volume": 1000},
        {"date": "2026-11-28", "open": 10, "high": 11, "low": 10,
         "close": 11, "volume": 1200},
        {"date": "2026-11-30", "open": 11, "high": 12.1, "low": 11,
         "close": 12.1, "volume": 1500},
    ], source="test")
    res = client.post("/api/data/derive", json={
        "capability": "limit.pool", "symbols": ["600519"], "count": 10,
    })
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["ruleVersion"] == "cn-limit-1"
    assert body["rows"][0]["limitType"] == "up"
    assert body["rows"][0]["streak"] == 2
    assert body["counts"] == {"up": 1}
    assert body["summary"]["rows"] == 3
    stored = store.derived_rows("limit.pool", as_of="2026-11-30")
    assert len(stored) == 1
    assert stored[0]["payload"]["streak"] == 2


def test_derive_limit_pool_incremental_only_writes_new_days(api) -> None:
    client, _ = api
    store = client.app.state.data_store
    store.upsert_bars("600519", [
        {"date": "2026-11-27", "open": 10, "high": 10.2, "low": 9.9,
         "close": 10, "volume": 1000},
        {"date": "2026-11-28", "open": 10, "high": 11, "low": 10,
         "close": 11, "volume": 1200},
        {"date": "2026-11-30", "open": 11, "high": 12.1, "low": 11,
         "close": 12.1, "volume": 1500},
    ], source="test")
    first = client.post("/api/data/derive", json={
        "capability": "limit.pool", "symbols": ["600519"],
        "count": 10, "incremental": True,
    }).json()
    assert first["written"] == 3
    assert first["skipped"] == 0

    second = client.post("/api/data/derive", json={
        "capability": "limit.pool", "symbols": ["600519"],
        "count": 10, "incremental": True,
    }).json()
    assert second["written"] == 0
    assert second["skipped"] == 3

    store.upsert_bars("600519", [
        {"date": "2026-12-01", "open": 12.1, "high": 13.31, "low": 12,
         "close": 13.31, "volume": 1800},
    ], source="test")
    third = client.post("/api/data/derive", json={
        "capability": "limit.pool", "symbols": ["600519"],
        "count": 10, "incremental": True,
    }).json()
    assert third["written"] == 1
    assert third["skipped"] == 3
    assert store.derived_summary("limit.pool")["rows"] == 4


def test_derive_adj_factor_from_imported_events(api) -> None:
    """除权除息文件 → 累计因子落 adj_factor → 能力矩阵从 empty 变可用。"""
    client, registry = api
    store = client.app.state.data_store
    dataset = store.add_file_dataset(
        capability="adj.factor", name="csi-div.csv", source_path="/tmp/a.csv",
        stored_path="/tmp/a.csv", format="csv", columns=["symbol", "as_of",
                                                          "pre_close", "cash_div",
                                                          "split_ratio"],
        mapping={}, row_count=2, symbol_count=1,
        start_date="2026-06-19", end_date="2026-07-01")
    store.add_file_records(dataset["id"], "adj.factor", [
        {"symbol": "USHA600519", "asOf": "2026-06-19",
         "payload": {"pre_close": 100, "cash_div": 2, "split_ratio": 0}},
        {"symbol": "USHA600519", "asOf": "2026-07-01",
         "payload": {"pre_close": 50, "cash_div": 0, "split_ratio": 1}},
    ])
    res = client.post("/api/data/derive", json={"capability": "adj.factor"})
    assert res.status_code == 200
    body = res.json()
    assert body["written"] == 2
    assert body["summary"]["rows"] == 2
    factors = store.adj_factors("600519")
    assert factors[0]["factor"] == 0.98
    # (50-0)/50/(1+1)=0.5，累乘 0.98*0.5=0.49
    assert factors[-1]["factor"] == 0.49

    matrix = {item["id"]: item for item in registry.matrix()}
    assert matrix["adj.factor"]["status"] == "ok"
    assert "2 条因子" in matrix["adj.factor"]["providers"][0]["detail"]


def test_derive_adj_factor_without_events_is_honest(api) -> None:
    client, _ = api
    res = client.post("/api/data/derive", json={"capability": "adj.factor"})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "DATA_DERIVE_NO_INPUT"


def test_derive_rejects_unknown_capability_and_short_history(api) -> None:
    client, _ = api
    store = client.app.state.data_store
    store.upsert_bars("600519", [{"date": "2026-11-30", "close": 10}],
                      source="test")
    bad = client.post("/api/data/derive", json={
        "capability": "lhb.detail", "symbols": ["600519"],
    })
    assert bad.status_code == 422
    assert bad.json()["detail"]["code"] == "DATA_DERIVE_UNSUPPORTED"
    short = client.post("/api/data/derive", json={
        "capability": "limit.pool", "symbols": ["600519"],
    })
    assert short.status_code == 422
    assert short.json()["detail"]["code"] == "DATA_DERIVE_NO_INPUT"



# --- P4 公共研究源：开关、落库、缓存与失败信封 ---------------------------------

class StubResearch:
    """替身公共源：验证 API 接线与「先缓存后出网」的策略，不出网。"""

    def __init__(self, status: str = "ok") -> None:
        self.status = status
        self.calls: list[tuple[str, str, int]] = []

    async def fetch(self, capability: str, symbol: str, *, limit: int = 20):
        self.calls.append((capability, symbol, limit))
        ok = self.status != "failed"
        return ResearchFetch(
            capability=capability, symbol=symbol, status=self.status,
            items=[{"asOf": "2026-09-30", "revenue": 1.0}] if ok else [],
            missing=[],
            errors=[] if ok else [{"class": "timeout", "message": "公共源超时"}],
            source="eastmoney_public", url="https://example.invalid",
            latency_ms=12, fetched_at="2026-12-14T10:00:00",
        )


def test_research_needs_switch_before_any_network(api) -> None:
    client, _ = api
    client.app.state.public_research = StubResearch()
    res = client.get("/api/data/research/fundamental.report?symbol=600519")
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "PUBLIC_SOURCES_DISABLED"
    assert client.app.state.public_research.calls == []


def test_research_fetch_lands_then_serves_cache(api) -> None:
    client, registry = api
    stub = StubResearch()
    client.app.state.public_research = stub
    registry.public_sources = True

    first = client.get(
        "/api/data/research/fundamental.report?symbol=USHA600519&limit=5")
    assert first.status_code == 200
    body = first.json()
    assert body["cached"] is False
    assert body["written"] == 1
    assert body["symbol"] == "USHA600519"
    assert body["items"][0]["revenue"] == 1.0
    assert stub.calls == [("fundamental.report", "USHA600519", 5)]

    cached = client.get(
        "/api/data/research/fundamental.report?symbol=600519").json()
    assert cached["cached"] is True
    assert cached["status"] == "ok"
    assert cached["source"] == "eastmoney_public"
    # 命中缓存不再出网
    assert len(stub.calls) == 1

    again = client.get(
        "/api/data/research/fundamental.report?symbol=600519&refresh=1").json()
    assert again["cached"] is False
    assert len(stub.calls) == 2


def test_research_failure_is_200_envelope(api) -> None:
    client, registry = api
    client.app.state.public_research = StubResearch(status="failed")
    registry.public_sources = True
    res = client.get("/api/data/research/news.announcement?symbol=600519")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "failed"
    assert body["errors"][0]["class"] == "timeout"


def test_research_rejects_unsupported_capability(api) -> None:
    client, registry = api
    client.app.state.public_research = StubResearch()
    registry.public_sources = True
    res = client.get("/api/data/research/lhb.detail?symbol=600519")
    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail["code"] == "RESEARCH_CAPABILITY_UNSUPPORTED"
    assert "fundamental.report" in detail["detail"]["supported"]


def test_research_summary_reports_switch_and_coverage(api) -> None:
    client, registry = api
    client.app.state.public_research = StubResearch()
    body = client.get("/api/data/research/summary").json()
    assert body["enabled"] is False
    assert set(body["capabilities"]) == {
        "fundamental.report", "estimate.consensus",
        "valuation.history", "news.announcement"}
    registry.public_sources = True
    client.get("/api/data/research/valuation.history?symbol=600519")
    body = client.get("/api/data/research/summary").json()
    assert body["enabled"] is True
    assert body["summary"]["capabilities"]["valuation.history"]["symbols"] == 1


def test_public_probe_offline_marks_absent_with_reason(api) -> None:
    """断网：六项探测（四类按标的 + 板块目录/成分）都要落成 absent，并留下原因。"""
    client, registry = api

    class OfflineResearch:
        """断网时的真实形状：客户端把连接失败包成 failed + class=absent。"""

        async def fetch(self, capability, symbol, *, limit=3):
            return ResearchFetch(
                capability=capability, symbol=symbol, status="failed",
                errors=[{"class": "absent",
                         "message": "公共源不可达：All connection attempts failed"}],
                fetched_at="2026-12-14T10:00:00",
            )

        async def fetch_sector_directory(self, *, limit=100):
            return await self.fetch("sector.member", "DIRECTORY", limit=limit)

        async def fetch_sector_members(self, board, *, limit=400):
            return await self.fetch("sector.member", board, limit=limit)

    client.app.state.public_research = OfflineResearch()
    registry.public_sources = True
    res = client.post("/api/data/probe", json={"providers": ["public_research"]})
    assert res.status_code == 200
    run = res.json()["run"]
    assert run["total"] == 6
    assert run["ok"] == 0
    assert run["failed"] == 6

    caps = {c["id"]: c for c in res.json()["capabilities"]}
    for cap_id in ("fundamental.report", "estimate.consensus",
                   "valuation.history", "news.announcement", "sector.member"):
        cell = next(p for p in caps[cap_id]["providers"] if p["id"] == "public_research")
        assert cell["status"] == "absent"
        assert "不可达" in cell["errorMessage"]
        assert caps[cap_id]["status"] == "absent"


def test_probe_public_blocked_until_switch_on(api) -> None:
    client, registry = api
    client.app.state.public_research = StubResearch()
    blocked = client.post("/api/data/probe", json={"providers": ["public_research"]})
    assert blocked.status_code == 409
    registry.public_sources = True
    allowed = client.post("/api/data/probe", json={"providers": ["public_research"]})
    assert allowed.status_code == 200
    run = allowed.json()["run"]
    assert run["providerId"] == "public_research"
    assert run["total"] == 6


# --- P1 板块：可取数，投递只到模拟/实盘 -----------------------------------------

class StubSectors:
    """替身板块客户端：验证「先缓存后出网」与投递模式（sim/live 而非回测）的语义。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def fetch_sector_directory(self, *, limit: int = 100):
        self.calls.append(("directory", str(limit)))
        return ResearchFetch(
            capability="sector.member", symbol="DIRECTORY", status="ok",
            items=[{"asOf": "2026-12-14", "code": "BK0896", "name": "白酒",
                    "latestDate": "2026-12-12"}],
            source="eastmoney_public", fetched_at="2026-12-14T10:00:00")

    async def fetch_sector_members(self, board: str, *, limit: int = 400):
        self.calls.append(("members", board))
        return ResearchFetch(
            capability="sector.member", symbol="BK0896", status="ok",
            items=[{"asOf": "2026-12-14", "symbol": "600519", "name": "贵州茅台",
                    "boardCode": "BK0896", "boardName": "白酒", "isPrecise": True}],
            source="eastmoney_public", fetched_at="2026-12-14T10:00:00")


def test_sectors_need_switch_before_any_network(api) -> None:
    client, _ = api
    stub = StubSectors()
    client.app.state.public_research = stub
    assert client.get("/api/data/sectors").status_code == 409
    assert client.get("/api/data/sectors/BK0896/members").status_code == 409
    assert stub.calls == []


def test_sectors_fetch_then_serve_cache(api) -> None:
    client, registry = api
    stub = StubSectors()
    client.app.state.public_research = stub
    registry.public_sources = True

    first = client.get("/api/data/sectors").json()
    assert first["cached"] is False
    assert first["written"] == 1
    assert first["items"][0]["code"] == "BK0896"
    # 关键语义：模式要分开说——模拟/实盘能当标的池，回测不行
    assert first["runtimeDelivered"] is True
    assert first["runtimeModes"] == ["sim", "live"]
    assert "回测不投递" in first["note"]

    cached = client.get("/api/data/sectors").json()
    assert cached["cached"] is True
    assert cached["asOf"] == "2026-12-14"
    assert len(stub.calls) == 1

    members = client.get("/api/data/sectors/BK0896/members").json()
    assert members["cached"] is False
    assert members["board"] == "BK0896"
    assert members["items"][0]["symbol"] == "600519"
    assert members["runtimeModes"] == ["sim", "live"]
    again = client.get("/api/data/sectors/BK0896/members").json()
    assert again["cached"] is True
    assert len(stub.calls) == 2

    refreshed = client.get("/api/data/sectors?refresh=1").json()
    assert refreshed["cached"] is False
    assert len(stub.calls) == 3

