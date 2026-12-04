"""P2 本地数据仓：幂等写入、覆盖、复权隔离、质量事件。"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from quant_desk.data.store import DataStore, canonical_symbol, normalize_bar_rows


def _rows(n: int = 5, start_close: float = 10.0) -> list[dict]:
    base = date(2026, 1, 1)
    return [{
        "date": (base + timedelta(days=i)).isoformat(),
        "open": start_close + i, "high": start_close + i + 0.5,
        "low": start_close + i - 0.5, "close": start_close + i,
        "volume": 1000 + i, "amount": 20000 + i,
    } for i in range(n)]


def test_symbol_normalization() -> None:
    assert canonical_symbol("600519") == "USHA600519"
    assert canonical_symbol("300750") == "USZA300750"
    assert canonical_symbol("USHA.600519") == "USHA600519"
    assert canonical_symbol("510300.SH") == "USHA510300"
    assert canonical_symbol("510300") == "USHA510300"
    assert canonical_symbol("159915.SZ") == "USZA159915"
    assert canonical_symbol("SH510300") == "USHA510300"
    assert canonical_symbol("SZ159915") == "USZA159915"
    assert canonical_symbol("  ") == ""


def test_normalize_rows_drops_bad_rows_and_sorts() -> None:
    rows = normalize_bar_rows([
        {"date": "2026-11-02", "close": "10.5"},
        {"date": "2026-11-01", "close": 10},
        {"date": "", "close": 9},
        {"date": "2026-11-03", "close": None},
    ])
    assert [r["date"] for r in rows] == ["2026-11-01", "2026-11-02"]
    assert rows[0]["close"] == 10.0


def test_upsert_is_idempotent_and_keeps_adjust_separate(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "q.sqlite3")
    try:
        assert store.upsert_bars("600519", _rows(3), source="fqgate") == 3
        assert store.upsert_bars("600519", _rows(3), source="fqgate") == 3
        # 复权口径不同：不能互相覆盖
        store.upsert_bars("600519", [{"date": "2026-11-01", "close": 8}],
                          adjust="forward", source="fqgate")
        assert store.summary()["bars"] == 3
        assert store.summary(adjust="forward")["bars"] == 1
        assert store.has_enough("600519", 3)
        assert not store.has_enough("600519", 4)
    finally:
        store.close()


def test_bars_returns_latest_ascending(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "q.sqlite3")
    try:
        store.upsert_bars("600519", _rows(5), source="fqgate")
        rows = store.bars("600519", count=2)
        assert [r["close"] for r in rows] == [13.0, 14.0]
        assert rows[0]["date"] == "2026-01-04"
    finally:
        store.close()


def test_quality_events_and_gaps_roundtrip(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "q.sqlite3")
    try:
        store.add_quality_event("bar.daily", "local_store", "degraded",
                                symbol="600519", as_of="2026-11-01",
                                detail={"reason": "gateway_unavailable"})
        event = store.quality_events()[0]
        assert event["symbol"] == "USHA600519"
        assert event["detail"]["reason"] == "gateway_unavailable"
        store.record_gap("600519", "bar.daily", "2026-11-01", "2026-11-03",
                         "history_shortfall")
        gap = store.gaps()[0]
        assert gap["symbol"] == "USHA600519"
        assert gap["reason"] == "history_shortfall"
    finally:
        store.close()


def test_adj_factors_roundtrip_and_summary(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "q.sqlite3")
    try:
        assert store.upsert_adj_factors("600519", [
            {"date": "2026-06-19", "cumulative": 1.0},
            {"date": "2026-07-01", "cumulative": 0.98},
            {"date": "2026-07-02", "cumulative": 0},     # 非正：丢弃
            {"date": "", "cumulative": 0.9},             # 缺日期：丢弃
        ], source="derive_adj_factors") == 2
        # 同日重跑：覆盖不新增
        assert store.upsert_adj_factors("600519", [
            {"date": "2026-07-01", "cumulative": 0.97}],
            source="derive_adj_factors") == 1
        rows = store.adj_factors("600519")
        assert [r["date"] for r in rows] == ["2026-06-19", "2026-07-01"]
        assert rows[-1]["factor"] == 0.97
        assert store.latest_adj_factor("600519") == 0.97
        summary = store.adj_factor_summary()
        assert summary["symbols"] == 1 and summary["rows"] == 2
        assert summary["startDate"] == "2026-06-19"
    finally:
        store.close()


def test_calendar_and_missing_dates_use_local_union(tmp_path: Path) -> None:
    """缺口判定：日历＝全标的日期并集，"有日历没这只票"才算库内缺口。"""
    store = DataStore(tmp_path / "q.sqlite3")
    try:
        store.upsert_bars("600519", [
            {"date": "2026-11-03", "close": 10},
            {"date": "2026-11-04", "close": 10.2},
        ], source="fqgate")
        store.upsert_bars("300750", [
            {"date": "2026-11-02", "close": 20},
            {"date": "2026-11-03", "close": 20.5},
            {"date": "2026-11-04", "close": 21},
        ], source="fqgate")
        assert store.calendar_dates() == ["2026-11-02", "2026-11-03", "2026-11-04"]
        holes = store.missing_dates("600519", start="2026-11-02", end="2026-11-04")
        assert holes == ["2026-11-02"]
        assert store.missing_dates("600519", start="2026-11-03",
                                   end="2026-11-04") == []
    finally:
        store.close()
    store = DataStore(tmp_path / "q.sqlite3")
    try:
        rows = [
            {"symbol": "600519", "date": "2026-11-28", "limitType": "up",
             "streak": 1, "firstBoard": True},
            {"symbol": "300750", "date": "2026-11-28", "limitType": "none",
             "streak": 0, "firstBoard": False},
        ]
        assert store.upsert_derived("limit.pool", rows,
                                    rule_version="cn-limit-1") == 2
        # 同日同规则重跑：覆盖，不新增
        assert store.upsert_derived("limit.pool", rows,
                                    rule_version="cn-limit-1") == 2
        # 新规则版本：保留旧结果，可回放
        store.upsert_derived("limit.pool", rows, rule_version="cn-limit-2")
        summary = store.derived_summary("limit.pool")
        assert summary["rows"] == 4
        assert summary["symbols"] == 2
        assert summary["endDate"] == "2026-11-28"
        latest = store.derived_rows("limit.pool", rule_version="cn-limit-2",
                                    as_of="2026-11-28")
        assert len(latest) == 2
        assert latest[0]["symbol"] == "USHA600519"
        assert latest[0]["payload"]["limitType"] == "up"
    finally:
        store.close()


def test_derived_rows_filter_by_symbol(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "q.sqlite3")
    try:
        store.upsert_derived("profile.security", [
            {"symbol": "600519", "date": "2026-11-30", "board": "main_sh"},
            {"symbol": "300750", "date": "2026-11-30", "board": "chinext"},
        ], rule_version="cn-limit-1")
        rows = store.derived_rows("profile.security", symbol="300750")
        assert len(rows) == 1
        assert rows[0]["payload"]["board"] == "chinext"
        assert store.derived_summary("profile.security")["capabilities"] == 1
    finally:
        store.close()
