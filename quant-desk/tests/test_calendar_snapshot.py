"""交易日历快照：归一化、幂等、区间过滤、快照优先于并集、同步失败不毁旧数据。"""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.data.calendar import calendar_view, sync_calendar
from quant_desk.data.registry import DataRegistry
from quant_desk.data.store import DataStore
from quant_desk.trading_calendar import normalize_calendar_day


def _store(tmp_path: Path) -> DataStore:
    return DataStore(tmp_path / "q.sqlite3")


class FakeGateway:
    """只实现 trading_days；``payload`` 决定返回形状，``raises`` 模拟网关不可用。"""

    def __init__(self, payload=None, raises: Exception | None = None) -> None:
        self.payload = payload if payload is not None else {"records": []}
        self.raises = raises
        self.calls: list[tuple[str, str]] = []

    async def trading_days(self, start: str, end: str):
        self.calls.append((start, end))
        if self.raises:
            raise self.raises
        return self.payload


def test_normalize_calendar_day_accepts_three_shapes() -> None:
    assert normalize_calendar_day("20260105") == "2026-01-05"
    assert normalize_calendar_day("2026-01-05") == "2026-01-05"
    assert normalize_calendar_day("2026/01/05 09:30") == "2026-01-05"
    # 认不出的宁可丢，也不猜一个日期
    assert normalize_calendar_day("2026-13-40") == ""
    assert normalize_calendar_day("") == ""
    assert normalize_calendar_day(None) == ""


def test_upsert_is_idempotent_and_drops_unparsable(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        first = store.upsert_trading_calendar(
            ["2026-01-05", "20260106", "not-a-day", None], source="fqgate")
        again = store.upsert_trading_calendar(["2026-01-05", "2026-01-06"], source="fqgate")
        assert (first, again) == (2, 2)
        status = store.trading_calendar_status()
        assert status["days"] == 2
        assert (status["firstDay"], status["lastDay"]) == ("2026-01-05", "2026-01-06")
        assert status["source"] == "fqgate"
        assert store.trading_calendar_days() == ["2026-01-05", "2026-01-06"]
    finally:
        store.close()


def test_days_filter_by_range(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        store.upsert_trading_calendar(
            ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"], source="fqgate")
        assert store.trading_calendar_days(start="2026-01-06", end="2026-01-07") == \
            ["2026-01-06", "2026-01-07"]
        assert store.trading_calendar_days(end="2026-01-05") == ["2026-01-05"]
    finally:
        store.close()


def test_calendar_dates_prefers_snapshot_over_bar_union(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        # 日线并集里只有 01-05、01-06（这两天有数据）
        store.upsert_bars("600519", [
            {"date": "2026-01-05", "close": 10},
            {"date": "2026-01-06", "close": 10.1},
        ], source="fqgate")
        assert store.calendar_dates() == ["2026-01-05", "2026-01-06"]
        # 快照说明 01-07、01-08 也开市（这两天恰好没取到数据）→ 缺口应据此判断
        store.upsert_trading_calendar(
            ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"], source="fqgate")
        assert store.calendar_dates() == \
            ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]
        # 快照之外的区间退回并集，不会因为快照存在就返回空
        assert store.calendar_dates(start="2025-12-01", end="2025-12-31") == []
    finally:
        store.close()


def test_sync_writes_window_and_calls_gateway_once(tmp_path: Path) -> None:
    store = _store(tmp_path)
    gateway = FakeGateway({"records": [
        {"date": "2025-12-31"}, {"date": "2026-01-02"}, {"date": "2026-01-05"}]})
    try:
        result = asyncio.run(sync_calendar(store, gateway, start="2025-12-30",
                                          end="2026-01-05"))
        assert result["ok"] is True
        assert result["written"] == 3
        assert gateway.calls == [("20251230", "20260105")]
        assert store.trading_calendar_days() == \
            ["2025-12-31", "2026-01-02", "2026-01-05"]
    finally:
        store.close()


def test_sync_drops_dates_outside_requested_window(tmp_path: Path) -> None:
    store = _store(tmp_path)
    gateway = FakeGateway({"records": [
        {"date": "2025-01-02"}, {"date": "2026-01-05"}]})
    try:
        result = asyncio.run(sync_calendar(store, gateway, start="2026-01-01",
                                          end="2026-01-31"))
        assert result["written"] == 1
        assert store.trading_calendar_days() == ["2026-01-05"]
    finally:
        store.close()


def test_sync_failure_keeps_existing_snapshot(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        store.upsert_trading_calendar(["2026-01-05"], source="fqgate")
        broken = FakeGateway(raises=RuntimeError("gateway down"))
        result = asyncio.run(sync_calendar(store, broken, start="2026-01-01",
                                          end="2026-01-31"))
        assert result["ok"] is False
        assert "保持现有快照不变" in result["error"]
        # 旧快照还在
        assert store.trading_calendar_days() == ["2026-01-05"]
    finally:
        store.close()


def test_sync_without_gateway_or_dates_is_a_noop(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        empty = asyncio.run(sync_calendar(store, None))
        assert empty["ok"] is False and empty["written"] == 0
        blank = asyncio.run(sync_calendar(store, FakeGateway({"records": []})))
        assert blank["ok"] is False
        assert store.trading_calendar_status()["days"] == 0
    finally:
        store.close()


def test_view_reports_empty_snapshot_as_empty_not_error(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        view = calendar_view(store)
        assert view["count"] == 0
        assert view["snapshot"]["days"] == 0
        assert view["days"] == []
        assert "refresh=1" in view["note"]
    finally:
        store.close()


def test_view_flags_coverage_gap(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        # 01-05 与 02-10 之间空了一个多月：说明这段没同步过
        store.upsert_trading_calendar(["2026-01-05", "2026-02-10"], source="fqgate")
        view = calendar_view(store)
        assert view["coverageGaps"] == [["2026-01-05", "2026-02-10"]]
    finally:
        store.close()


def _app(tmp_path: Path, gateway: FakeGateway | None):
    app = create_app()
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    registry = DataRegistry(tmp_path / "quant_desk.sqlite3", store=store)
    app.state.data_store = store
    app.state.data_registry = registry
    app.state.fqgate = gateway
    return app, store, registry


def test_api_calendar_is_read_only_by_default(tmp_path: Path) -> None:
    gateway = FakeGateway({"records": [{"date": "2026-01-05"}]})
    app, store, registry = _app(tmp_path, gateway)
    try:
        client = TestClient(app)
        store.upsert_trading_calendar(["2026-01-05", "2026-01-06"], source="fqgate")
        body = client.get("/api/data/calendar").json()
        assert body["ok"] is True
        assert body["sync"] is None          # 默认不出网
        assert body["count"] == 2
        assert gateway.calls == []
    finally:
        store.close()
        registry.close()


def test_api_calendar_refresh_pulls_and_persists(tmp_path: Path) -> None:
    gateway = FakeGateway({"records": [{"date": "2026-01-05"}, {"date": "2026-01-06"}]})
    app, store, registry = _app(tmp_path, gateway)
    try:
        client = TestClient(app)
        body = client.get("/api/data/calendar",
                          params={"start": "2026-01-01", "end": "2026-01-31",
                                  "refresh": 1}).json()
        assert body["sync"]["ok"] is True
        assert body["sync"]["written"] == 2
        assert body["count"] == 2
        assert gateway.calls == [("20260101", "20260131")]
    finally:
        store.close()
        registry.close()


def test_api_calendar_without_refresh_source_still_answers(tmp_path: Path) -> None:
    app, store, registry = _app(tmp_path, None)
    try:
        client = TestClient(app)
        body = client.get("/api/data/calendar", params={"refresh": 1}).json()
        assert body["sync"]["ok"] is False
        assert body["count"] == 0
        assert body["snapshot"]["days"] == 0
    finally:
        store.close()
        registry.close()
