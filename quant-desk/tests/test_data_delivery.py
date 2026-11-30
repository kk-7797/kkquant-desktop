"""P3b：派生结果投递到策略数据线。"""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from quant_desk.backtest import run_backtest_with_factory
from quant_desk.data.bundle import build_bundle
from quant_desk.data.delivery import (
    DERIVED_LINES,
    DerivedCoverageError,
    attach_derived,
)
from quant_desk.data.store import DataStore
from quant_desk.runner.probe import StrategyRuntime
from quant_desk.strategy.loader import make_strategy_factory


def _bars() -> list[dict]:
    return [
        {"date": "2026-11-27", "open": 10, "high": 10.2, "low": 9.9,
         "close": 10, "volume": 100},
        {"date": "2026-11-28", "open": 10, "high": 11, "low": 10,
         "close": 11, "volume": 200},
        {"date": "2026-11-30", "open": 11, "high": 12.1, "low": 11,
         "close": 12.1, "volume": 300},
    ]


def _store(tmp_path: Path) -> DataStore:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    store.upsert_derived("limit.pool", [
        {"symbol": "600519", "date": "2026-11-27", "limitType": "none",
         "streak": 0, "firstBoard": False, "broken": False},
        {"symbol": "600519", "date": "2026-11-28", "limitType": "up",
         "streak": 1, "firstBoard": True, "broken": False},
        {"symbol": "600519", "date": "2026-11-30", "limitType": "up",
         "streak": 2, "firstBoard": False, "broken": False},
    ], rule_version="cn-limit-1", source="test")
    store.upsert_derived("profile.security", [
        {"symbol": "600519", "date": "2026-11-30", "board": "USHA",
         "isSt": False, "limitPct": 10, "lotSize": 100, "pitOk": True},
    ], rule_version="cn-limit-1", source="test")
    return store


def test_attach_limit_pool_and_profile_lines(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        bundle = attach_derived(
            build_bundle({}, _bars()), store, "USHA600519",
            required=["limit.pool", "profile.security"])
        assert len(bundle.bars) == 3
        first, second, third = bundle.bars
        assert first["limit_up"] == 0.0
        assert second["limit_up"] == 1.0
        assert second["limit_streak"] == 1.0
        assert second["first_board"] == 1.0
        assert third["limit_streak"] == 2.0
        assert third["first_board"] == 0.0
        # 画像按最新快照铺到每根 K 线
        assert first["limit_pct"] == 10.0
        assert third["lot_size"] == 100.0
        assert set(DERIVED_LINES).issubset(third)
        assert bundle.scalars["derived"]["lines"] == list(DERIVED_LINES)
    finally:
        store.close()


def test_unknown_limit_type_stays_nan_not_zero(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-11-27", "limitType": "unknown",
             "streak": 0, "firstBoard": None, "broken": False},
            {"symbol": "600519", "date": "2026-11-28", "limitType": "suspended",
             "streak": 0, "firstBoard": None, "broken": False},
            {"symbol": "600519", "date": "2026-11-30", "limitType": "none",
             "streak": 0, "firstBoard": False, "broken": False},
        ], rule_version="cn-limit-1", source="test")
        bundle = attach_derived(build_bundle({}, _bars()), store, "600519",
                                required=["limit.pool"])
        unknown, suspended, normal = bundle.bars
        for line in ("limit_up", "limit_down", "limit_streak",
                     "first_board", "limit_broken"):
            assert math.isnan(unknown[line]), line
            assert math.isnan(suspended[line]), line
        # none 是“确认未触板”：0，不是 NaN；first_board 也确认是 0
        assert normal["limit_up"] == 0.0
        assert normal["first_board"] == 0.0
    finally:
        store.close()


def test_unknown_board_profile_lot_size_is_nan(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        store.upsert_derived("profile.security", [
            {"symbol": "600519", "date": "2026-11-30", "board": "unknown",
             "isSt": None, "limitPct": None, "lotSize": 0, "pitOk": False},
        ], rule_version="cn-limit-1", source="test")
        bundle = attach_derived(build_bundle({}, _bars()), store, "600519",
                                required=["profile.security"])
        assert math.isnan(bundle.bars[0]["lot_size"])
        assert math.isnan(bundle.bars[0]["limit_pct"])
    finally:
        store.close()


def test_empty_limit_payload_is_not_treated_as_covered(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-11-30", "limitType": "",
             "streak": None, "firstBoard": None, "broken": False},
        ], rule_version="cn-limit-1", source="test")
        with pytest.raises(DerivedCoverageError):
            attach_derived(build_bundle({}, _bars()), store, "600519",
                           required=["limit.pool"])
    finally:
        store.close()


def test_optional_profile_missing_warns(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        bundle = attach_derived(build_bundle({}, _bars()), store, "600519",
                                optional=["profile.security"])
        assert all(math.isnan(bar["limit_pct"]) for bar in bundle.bars)
        assert any(item["capability"] == "profile.security"
                   for item in bundle.quality)
    finally:
        store.close()


def test_no_store_optional_derived_warns(tmp_path: Path) -> None:
    bundle = attach_derived(build_bundle({}, _bars()), None, "600519",
                            optional=["limit.pool"])
    assert bundle.quality
    assert math.isnan(bundle.bars[0].get("limit_up", math.nan))


def test_derived_rows_cache_is_copy_and_invalidates(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        first = store.derived_rows("limit.pool", symbol="600519")
        assert len(first) == 3
        first[0]["payload"]["limitType"] = "tampered"
        second = store.derived_rows("limit.pool", symbol="600519")
        assert second[0]["payload"]["limitType"] != "tampered"
        recent = store.derived_rows(
            "limit.pool", symbol="600519", since="2026-11-29")
        assert [r["asOf"] for r in recent] == ["2026-11-30"]
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-12-01", "limitType": "none",
             "streak": 0, "firstBoard": False, "broken": False},
        ], rule_version="cn-limit-1", source="test")
        assert len(store.derived_rows("limit.pool", symbol="600519")) == 4
    finally:
        store.close()


def test_latest_rule_version_wins_same_day(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        monkeypatch.setattr("quant_desk.data.store._now",
                            lambda: "2026-12-01T09:00:00")
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-11-30", "limitType": "none",
             "streak": 0, "firstBoard": False, "broken": False},
        ], rule_version="old-rule", source="test")
        monkeypatch.setattr("quant_desk.data.store._now",
                            lambda: "2026-12-01T09:05:00")
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-11-30", "limitType": "up",
             "streak": 1, "firstBoard": True, "broken": False},
        ], rule_version="cn-limit-2", source="test")
        bundle = attach_derived(build_bundle({}, _bars()), store, "600519",
                                required=["limit.pool"])
        assert bundle.bars[-1]["limit_up"] == 1.0
        assert store.derived_summary("limit.pool")["ruleVersion"] == "cn-limit-2"
    finally:
        store.close()


def test_required_limit_pool_missing_raises(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        with pytest.raises(DerivedCoverageError) as err:
            attach_derived(build_bundle({}, _bars()), store, "600519",
                           required=["limit.pool"])
        assert "生成涨停池" in str(err.value)
    finally:
        store.close()


def test_required_limit_pool_latest_day_missing_raises(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-11-28", "limitType": "up",
             "streak": 1, "firstBoard": True, "broken": False},
        ], rule_version="cn-limit-1", source="test")
        with pytest.raises(DerivedCoverageError) as err:
            attach_derived(build_bundle({}, _bars()), store, "600519",
                           required=["limit.pool"])
        assert "2026-11-30" in str(err.value)
    finally:
        store.close()


def test_optional_limit_pool_missing_is_nan_with_quality(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        bundle = attach_derived(build_bundle({}, _bars()), store, "600519",
                                optional=["limit.pool"])
        assert all(math.isnan(bar["limit_up"]) for bar in bundle.bars)
        assert any(item["capability"] == "limit.pool"
                   for item in bundle.quality)
    finally:
        store.close()


def test_partial_history_delivers_nan_and_reports_gap(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-11-30", "limitType": "up",
             "streak": 1, "firstBoard": False, "broken": False},
        ], rule_version="cn-limit-1", source="test")
        bundle = attach_derived(build_bundle({}, _bars()), store, "600519",
                                required=["limit.pool"])
        assert math.isnan(bundle.bars[0]["limit_up"])
        assert bundle.bars[-1]["limit_up"] == 1.0
        assert any("覆盖 1/3" in item["message"] for item in bundle.quality)
    finally:
        store.close()


def test_no_derived_requirement_leaves_bars_untouched(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        bundle = attach_derived(build_bundle({}, _bars()), store, "600519")
        assert all("limit_up" not in bar for bar in bundle.bars)
    finally:
        store.close()


def test_required_derived_without_store_raises() -> None:
    with pytest.raises(DerivedCoverageError):
        attach_derived(build_bundle({}, _bars()), None, "600519",
                       required=["profile.security"])


def test_backtest_strategy_can_read_limit_up_line(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        bundle = attach_derived(
            build_bundle({}, _bars()), store, "600519",
            required=["limit.pool"])
        code = '''
class LimitUpDemo(bt.Strategy):
    def next(self):
        if self.data.limit_up[0] == 1.0:
            if not self.position:
                self.buy(size=100)
            else:
                self.sell(size=100)
'''
        report = run_backtest_with_factory(
            bundle.bars, make_strategy_factory(code),
            strategy_name="limit-up-demo", cash=100000.0, commission=0.0)
        # 第二天涨停买入、第三天涨停卖出，至少一笔成交
        assert report["fills"]
    finally:
        store.close()


def test_live_runtime_can_read_limit_up_line(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        bars = attach_derived(
            build_bundle({}, _bars()), store, "600519",
            required=["limit.pool"]).bars
        code = '''
class LimitUpLive(bt.Strategy):
    def next(self):
        if self.data.limit_up[0] == 1.0 and not self.position:
            self.buy(size=100)
'''
        runtime = StrategyRuntime(
            make_strategy_factory(code), symbol="600519",
            initial_cash=100000.0)
        try:
            intents = runtime.push(bars)
        finally:
            runtime.stop()
        assert [i.side for i in intents] == ["buy"]
    finally:
        store.close()
