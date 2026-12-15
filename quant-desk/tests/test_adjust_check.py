"""前复权对账：与基准无关的隐含除权系数，三种不一致分开报。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.data.adjust import check_forward_consistency
from quant_desk.data.registry import DataRegistry
from quant_desk.data.store import DataStore


def _bars(days: list[str], closes: list[float]) -> list[dict]:
    return [{"date": d, "open": c, "high": c, "low": c, "close": c, "volume": 100}
            for d, c in zip(days, closes, strict=True)]


DAYS = ["2026-06-10", "2026-06-11", "2026-06-12", "2026-06-15"]
RAW = [10.0, 10.2, 9.0, 9.1]          # 06-12 除权：10.2 → 9.0（10 派 1.2 现金）
# 前复权：把 06-12 之前的收盘按 0.882353 缩放（9.0/10.2 = 0.8823529…）
FACTOR = round(9.0 / 10.2, 10)


def test_consistent_when_factor_matches_price_jump() -> None:
    raw = _bars(DAYS, RAW)
    forward = _bars(DAYS, [round(c * FACTOR, 4) if i < 2 else c
                           for i, c in enumerate(RAW)])
    result = check_forward_consistency(raw, forward, [
        {"date": "2026-06-12", "cumulative": FACTOR}])
    assert result["status"] == "consistent"
    assert result["checked"] == 3
    assert result["jumps"] == []
    assert result["maxDeviationPct"] is not None
    assert result["maxDeviationPct"] < result["tolerancePct"]


def test_price_only_when_factor_table_missed_the_event() -> None:
    raw = _bars(DAYS, RAW)
    forward = _bars(DAYS, [round(c * FACTOR, 4) if i < 2 else c
                           for i, c in enumerate(RAW)])
    result = check_forward_consistency(raw, forward, [])   # 因子表空
    assert result["status"] == "differs"
    assert [j["kind"] for j in result["jumps"]] == ["price_only"]
    assert result["jumps"][0]["date"] == "2026-06-12"
    assert result["jumps"][0]["factorRatio"] == 1.0


def test_factor_only_when_forward_series_not_updated() -> None:
    # 因子表记了除权，但来源前复权价根本没跟着变（等于还是原始价）
    raw = _bars(DAYS, RAW)
    result = check_forward_consistency(raw, raw, [
        {"date": "2026-06-12", "cumulative": FACTOR}])
    assert result["status"] == "differs"
    assert [j["kind"] for j in result["jumps"]] == ["factor_only"]
    assert result["jumps"][0]["priceRatio"] == 1.0


def test_mismatch_when_magnitudes_differ() -> None:
    raw = _bars(DAYS, RAW)
    forward = _bars(DAYS, [round(c * 0.95, 4) if i < 2 else c
                           for i, c in enumerate(RAW)])   # 价格按 5% 折算，因子只记 11.8%
    result = check_forward_consistency(raw, forward, [
        {"date": "2026-06-12", "cumulative": FACTOR}])
    assert result["status"] == "differs"
    assert [j["kind"] for j in result["jumps"]] == ["mismatch"]
    assert abs(result["jumps"][0]["deviationPct"]) > 1


def test_small_rounding_noise_is_not_a_jump() -> None:
    raw = _bars(DAYS, [10.0, 10.2, 10.3, 10.4])
    # 前复权价只差千分之一：不得报不一致
    forward = _bars(DAYS, [9.99, 10.19, 10.29, 10.39])
    result = check_forward_consistency(raw, forward, [])
    assert result["status"] == "consistent"


def test_insufficient_without_common_days() -> None:
    result = check_forward_consistency(
        _bars(["2026-06-10"], [10.0]), [], [])
    assert result["status"] == "insufficient"
    assert "交集" in result["reason"]


def test_one_sided_days_are_skipped_not_guessed() -> None:
    raw = _bars(DAYS, RAW)
    forward = _bars(DAYS[:3], RAW[:3])
    result = check_forward_consistency(raw, forward, [])
    # 只对 06-10~06-12 那天有交集的两组做校验，最后一天没前复权价就不算
    assert result["days"] == 3
    assert result["checked"] == 2


def test_factor_is_carried_forward_between_event_days() -> None:
    days = ["2026-06-10", "2026-06-11", "2026-06-12", "2026-06-15", "2026-06-16"]
    raw = _bars(days, [10.0, 10.0, 10.0, 10.0, 10.0])
    forward = _bars(days, [round(10.0 * FACTOR, 4)] * 2 + [10.0, 10.0, 10.0])
    result = check_forward_consistency(raw, forward, [
        {"date": "2026-06-12", "cumulative": FACTOR}])
    # 06-12 之后没有新事件，因子沿用上一个累计值 → 不应再报跳变
    assert result["status"] == "consistent"
    assert result["checked"] == 4


def _app(tmp_path: Path):
    app = create_app()
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    registry = DataRegistry(tmp_path / "quant_desk.sqlite3", store=store)
    app.state.data_store = store
    app.state.data_registry = registry
    return app, store, registry


def test_api_check_reports_missing_forward_series(tmp_path: Path) -> None:
    app, store, registry = _app(tmp_path)
    try:
        store.upsert_bars("600519", _bars(DAYS, RAW), source="fqgate")
        client = TestClient(app)
        body = client.get("/api/data/adjust/check",
                          params={"symbol": "600519"}).json()
        assert body["symbol"] == "USHA600519"
        assert body["rawBars"] == 4
        assert body["forwardBars"] == 0
        assert body["check"]["status"] == "insufficient"
    finally:
        store.close()
        registry.close()


def test_api_check_rejects_bad_symbol_and_clamps_count(tmp_path: Path) -> None:
    app, store, registry = _app(tmp_path)
    try:
        client = TestClient(app)
        assert client.get("/api/data/adjust/check",
                          params={"symbol": "  "}).status_code == 422
        body = client.get("/api/data/adjust/check",
                          params={"symbol": "600519", "count": 1}).json()
        assert body["requested"] == 5            # 少于 5 根不校验，避免单日噪声
    finally:
        store.close()
        registry.close()
