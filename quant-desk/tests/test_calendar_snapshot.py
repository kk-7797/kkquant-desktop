"""交易日历快照：归一化、幂等、区间过滤、快照优先于并集、同步失败不毁旧数据。"""
from __future__ import annotations

import asyncio
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.data.calendar import calendar_view, sync_calendar
from quant_desk.data.registry import DataRegistry
from quant_desk.data.store import DataStore
from quant_desk.trading_calendar import load_holidays, normalize_calendar_day, save_holidays


def _store(tmp_path: Path) -> DataStore:
    return DataStore(tmp_path / "q.sqlite3")


class FakeGateway:
    """实现 trading_days 与 klines；``payload``/``bars`` 决定返回，``raises`` 模拟不可用。"""

    def __init__(self, payload=None, raises: Exception | None = None,
                 bars: list[dict] | None = None,
                 bars_raises: Exception | None = None) -> None:
        self.payload = payload if payload is not None else {"records": []}
        self.raises = raises
        self.bars = bars
        self.bars_raises = bars_raises
        self.calls: list[tuple[str, str]] = []
        self.bar_calls: list[tuple[str, str, str, str]] = []

    async def trading_days(self, start: str, end: str):
        self.calls.append((start, end))
        if self.raises:
            raise self.raises
        return self.payload

    async def klines(self, market: str, code: str, *, start_date=None, end_date=None,
                     interval="day", adjust="forward", **_):
        self.bar_calls.append((market, code, str(start_date), str(end_date)))
        if self.bars_raises:
            raise self.bars_raises
        return list(self.bars or [])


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


def test_sync_falls_back_to_index_bars_when_gateway_calendar_down(tmp_path: Path) -> None:
    """网关没有日历端点时，按上证指数日线反推——这是本机默认形态。"""
    store = _store(tmp_path)
    gateway = FakeGateway(raises=RuntimeError("kkdate 无该能力：交易日历"), bars=[
        {"date": "2026-01-05"}, {"date": "2026-01-06"},
        {"date": "2026-01-08"}, {"date": "2025-12-31"},
    ])
    try:
        result = asyncio.run(sync_calendar(store, gateway, start="2026-01-01", end="2026-01-31"))
        assert result["ok"] is True
        assert result["derived"] is True
        assert result["source"] == "index.kline:SH.000001"
        assert result["written"] == 3
        assert (result["firstDay"], result["lastDay"]) == ("2026-01-05", "2026-01-08")
        assert "交易日历" in result["priorError"]      # 网关那边的失败原因没被吞掉
        assert gateway.bar_calls == [("SH", "000001", "2026-01-01", "2026-01-31")]
        assert store.trading_calendar_status()["source"] == "index.kline:SH.000001"
        # 12-31 在窗口外，不许混进快照
        assert store.trading_calendar_days() == ["2026-01-05", "2026-01-06", "2026-01-08"]
    finally:
        store.close()


def test_gateway_calendar_wins_over_index_fallback(tmp_path: Path) -> None:
    """两条都拿得到时用网关的：官方日历不该被反推覆盖。"""
    store = _store(tmp_path)
    gateway = FakeGateway({"records": [{"date": "2026-01-07"}]},
                          bars=[{"date": "2026-01-05"}])
    try:
        result = asyncio.run(sync_calendar(store, gateway, start="2026-01-01", end="2026-01-31"))
        assert result["ok"] is True and result["derived"] is False
        assert result["source"] == "fqgate"
        assert gateway.bar_calls == []
        assert store.trading_calendar_days() == ["2026-01-07"]
    finally:
        store.close()


def test_both_sources_down_keeps_snapshot_and_names_both_reasons(tmp_path: Path) -> None:
    store = _store(tmp_path)
    gateway = FakeGateway(raises=RuntimeError("gateway down"),
                          bars_raises=RuntimeError("bars down"))
    try:
        store.upsert_trading_calendar(["2026-01-05"], source="fqgate")
        result = asyncio.run(sync_calendar(store, gateway, start="2026-01-01", end="2026-01-31"))
        assert result["ok"] is False and result["written"] == 0
        assert "gateway down" in result["error"]
        assert "bars down" in result["error"]          # 两边的失败都要说清楚
        assert "保持现有快照不变" in result["error"]
        assert store.trading_calendar_days() == ["2026-01-05"]
    finally:
        store.close()


def test_view_says_where_the_calendar_came_from(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        empty = calendar_view(store)
        assert empty["sourceKind"] is None
        assert "refresh=1" in empty["note"]

        store.upsert_trading_calendar(["2026-01-05", "2026-01-06"],
                                      source="index.kline:SH.000001")
        derived = calendar_view(store)
        assert derived["sourceKind"] == "index"
        assert "上证指数日线反推" in derived["note"]

        store.upsert_trading_calendar(["2026-01-05"], source="fqgate")
        # 01-06 还是 index 来源 → 快照混源；只改一天的来源不该被当成「整份都是网关」
        mixed = calendar_view(store)
        assert mixed["sourceKind"] == "mixed"
        assert "混了两种来源" in mixed["note"]
    finally:
        store.close()

    fresh = _store(tmp_path / "b")
    try:
        fresh.upsert_trading_calendar(["2026-01-05"], source="fqgate")
        assert calendar_view(fresh)["sourceKind"] == "gateway"
    finally:
        fresh.close()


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


def _january_weekdays() -> list[str]:
    """2026-01-01~01-31 的工作日（假期自己从这里剔除）。"""
    day = date(2026, 1, 1)
    out = []
    while day <= date(2026, 1, 31):
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def _trading_days_except(*skip: str) -> list[dict]:
    return [{"date": d} for d in _january_weekdays() if d not in skip]


def test_sync_calendar_writes_holidays_next_to_store(tmp_path: Path) -> None:
    """日历同步顺带把休市日导进节假日文件——不再等模拟盘结算才产出。"""
    store = _store(tmp_path)
    gateway = FakeGateway({"records": _trading_days_except("2026-01-01", "2026-01-02")})
    try:
        result = asyncio.run(sync_calendar(store, gateway,
                                           start="2026-01-01", end="2026-01-31"))
        info = result["holidays"]
        assert info["ok"] is True
        assert info["written"] == 2
        assert info["judgedUntil"] == "2026-01-30"      # 最后一个工作日
        assert load_holidays(tmp_path) == {"2026-01-01", "2026-01-02"}
    finally:
        store.close()


def test_sync_calendar_holiday_file_is_cleaned_both_ways(tmp_path: Path) -> None:
    """区间内以日历为准：误判的要清掉，漏记的要补上，区间外的旧记录保留。"""
    store = _store(tmp_path)
    save_holidays(tmp_path, ["2026-01-20", "2025-05-01"])   # 01-20 是误判，05-01 在区间外
    gateway = FakeGateway({"records": _trading_days_except("2026-01-01")})
    try:
        result = asyncio.run(sync_calendar(store, gateway,
                                           start="2026-01-01", end="2026-01-31"))
        assert result["holidays"]["added"] == 1
        assert result["holidays"]["removed"] == 1
        assert load_holidays(tmp_path) == {"2025-05-01", "2026-01-01"}
    finally:
        store.close()


def test_sync_calendar_leaves_holidays_alone_when_calendar_is_thin(tmp_path: Path) -> None:
    """日历只有几天时不许落盘：照它算会把大半工作日判成休市。"""
    store = _store(tmp_path)
    save_holidays(tmp_path, ["2025-05-01"])
    gateway = FakeGateway({"records": [{"date": "2026-01-05"}, {"date": "2026-01-06"}]})
    try:
        result = asyncio.run(sync_calendar(store, gateway,
                                           start="2026-01-01", end="2026-01-31"))
        assert result["ok"] is True                      # 日历照样落库
        assert result["holidays"]["ok"] is False
        assert load_holidays(tmp_path) == {"2025-05-01"}
    finally:
        store.close()


def test_sync_calendar_holidays_take_effect_in_same_process(tmp_path: Path) -> None:
    """写完文件后同进程的交易日判定立刻改口（不必重启）。"""
    from quant_desk.clients import hours
    from quant_desk.clients.hours import set_holiday_source

    store = _store(tmp_path)
    gateway = FakeGateway({"records": _trading_days_except("2026-01-01")})
    set_holiday_source(tmp_path)
    try:
        assert hours.is_trading_day(date(2026, 1, 1)) is True    # 同步前：只按星期几
        asyncio.run(sync_calendar(store, gateway, start="2026-01-01", end="2026-01-31"))
        assert hours.is_trading_day(date(2026, 1, 1)) is False
        assert hours.is_trading_day(date(2026, 1, 2)) is True
    finally:
        set_holiday_source(None)
        store.close()


def test_sync_calendar_without_store_path_skips_holidays(tmp_path: Path) -> None:
    """拿不到数据仓位置就跳过这一步，日历同步本身照旧成功。"""

    class _BareStore:
        def __init__(self) -> None:
            self.inner = _store(tmp_path)

        def upsert_trading_calendar(self, *a, **kw):
            return self.inner.upsert_trading_calendar(*a, **kw)

    store = _BareStore()
    gateway = FakeGateway({"records": [{"date": "2026-01-05"}]})
    try:
        result = asyncio.run(sync_calendar(store, gateway,
                                           start="2026-01-01", end="2026-01-31"))
        assert result["ok"] is True
        assert result["holidays"] is None
    finally:
        store.inner.close()


def _december_weekdays(first: date, last: date) -> list[str]:
    out: list[str] = []
    day = first
    while day <= last:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def test_sync_calendar_learns_future_open_days_from_holiday_feed(tmp_path: Path) -> None:
    """放假安排能证明未来的开市日：12-16 以后没有 K 线，也不该被当成「没证据」。"""
    store = _store(tmp_path)
    past = _december_weekdays(date(2026, 12, 1), date(2026, 12, 15))
    future = [d for d in _december_weekdays(date(2026, 12, 16), date(2026, 12, 31))
              if d != "2026-12-25"]
    gateway = FakeGateway(
        {
            "data": [
                {
                    "trading_days": past,
                    "holidays": ["2026-12-25"],
                    "complete": True,
                    "covered_until": "2026-12-15",
                    "holiday_source": "snapshot",
                    "holiday_covered_until": "2026-12-31",
                    "open_days": future,
                    "open_today": True,
                }
            ]
        }
    )
    try:
        result = asyncio.run(
            sync_calendar(store, gateway, start="2026-12-01", end="2026-12-31",
                          today=date(2026, 12, 15))
        )
        assert result["ok"] is True
        assert result["derived"] is False
        assert result["openDays"] == len(future)
        assert result["holidayCoveredUntil"] == "2026-12-31"
        assert result["lastDay"] == "2026-12-31"
        # 未来开市日单独标来源：它不是成交出来的证据
        sources = {s["source"] for s in store.trading_calendar_status()["sources"]}
        assert sources == {"fqgate", "fqgate.open"}
        assert store.trading_calendar_days(start="2026-12-16") == future
        # 未来的休市日也要落进节假日文件：12-25 还没到，交易时段判定当天就得认识它
        assert load_holidays(tmp_path) == {"2026-12-25"}
    finally:
        store.close()


def test_sync_calendar_without_open_days_reports_zero(tmp_path: Path) -> None:
    """老网关没有 open_days：如实回 0，不能凭空补一段未来开市日。"""
    store = _store(tmp_path)
    gateway = FakeGateway({"records": [{"date": "2026-01-05"}, {"date": "2026-01-06"}]})
    try:
        result = asyncio.run(sync_calendar(store, gateway,
                                           start="2026-01-01", end="2026-01-31"))
        assert result["openDays"] == 0
        assert result["holidayCoveredUntil"] is None
        assert store.trading_calendar_days() == ["2026-01-05", "2026-01-06"]
    finally:
        store.close()
