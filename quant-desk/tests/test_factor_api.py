"""因子研究 API（P2）：路由接线与失败显性，不跑 lifespan，注入假数据源。"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.data.registry import DataRegistry
from quant_desk.data.store import DataStore


class BarsGateway:
    """给足凸序列 K 线：动量因子与未来收益强正相关，便于验证 report 结构。"""

    async def health(self):
        return {"connected": True}

    async def klines(self, market, code, count=500, interval="day", **kwargs):
        start = date(2024, 1, 1)
        bars = [
            {"date": (start + timedelta(days=i)).isoformat(),
             "open": 100.0 + 0.5 * i * i, "high": 100.0 + 0.5 * i * i,
             "low": 100.0 + 0.5 * i * i, "close": 100.0 + 0.5 * i * i,
             "volume": 1_000_000}
            for i in range(min(int(count), 160))
        ]
        return "test", bars


@pytest.fixture()
def api(tmp_path: Path):
    app = create_app()
    store = DataStore(tmp_path / "qd.sqlite3")
    registry = DataRegistry(tmp_path / "qd.sqlite3", store=store)
    app.state.data_store = store
    app.state.data_registry = registry
    # resolver=None 会让 _strict_backtest_klines 走 app.state.market.klines
    app.state.market = BarsGateway()
    client = TestClient(app)
    try:
        yield client
    finally:
        store.close()
        registry.close()


def test_factors_endpoint_lists_builtin(api):
    r = api.get("/api/factor/factors")
    assert r.status_code == 200
    names = [f["name"] for f in r.json()["factors"]]
    assert "momentum" in names and "reversal" in names
    assert all("min_bars" in f for f in r.json()["factors"])


def test_ic_endpoint_returns_ic(api):
    r = api.post("/api/factor/ic", json={"code": "600000", "factor": "momentum", "count": 120})
    assert r.status_code == 200
    body = r.json()
    assert "error" not in body
    assert body["ic"] > 0.8
    assert body["samples"] > 0


def test_report_has_all_three_sections(api):
    r = api.post("/api/factor/report", json={"code": "600000", "factor": "momentum", "count": 120})
    assert r.status_code == 200
    body = r.json()
    assert set(["ic", "layered", "oos"]).issubset(body)
    assert "error" not in body["ic"]
    assert len(body["layered"]["rows"]) == 5


def test_unknown_factor_is_visible_not_500(api):
    r = api.post("/api/factor/ic", json={"code": "600000", "factor": "no_such", "count": 120})
    assert r.status_code == 200
    assert "error" in r.json()
    assert "未知因子" in r.json()["error"]


def test_invalid_params_are_visible(api):
    r = api.post("/api/factor/ic", json={
        "code": "600000", "factor": "momentum", "count": 120,
        "params": {"window": 0},
    })
    assert r.status_code == 200
    assert "error" in r.json()


def test_no_klines_is_404(api):
    class Empty:
        async def klines(self, *a, **k):
            return "test", []  # _strict_backtest_klines 期待 (source, rows) 二元组

    api.app.state.market = Empty()
    r = api.post("/api/factor/ic", json={"code": "600000", "count": 120})
    assert r.status_code == 404


def test_compare_endpoint_returns_all_factors_rows(api):
    r = api.post("/api/factor/compare", json={
        "code": "600000", "count": 120, "horizon": 3, "layers": 5})
    assert r.status_code == 200
    body = r.json()
    assert "error" not in body
    names = [row["factor"] for row in body["factors"]]
    assert names == ["momentum", "reversal", "volatility", "volume_ratio"]
    by_name = {row["factor"]: row for row in body["factors"]}
    assert by_name["momentum"]["status"] == "ok"
    assert by_name["momentum"]["ic"] > 0.8
    assert "不排序" in body["note"]


def test_compare_endpoint_unknown_factor_row_error_visible(api):
    r = api.post("/api/factor/compare", json={
        "code": "600000", "count": 120, "factors": ["momentum", "no_such"]})
    assert r.status_code == 200
    rows = r.json()["factors"]
    assert rows[0]["factor"] == "momentum" and rows[0]["status"] == "ok"
    assert rows[1]["factor"] == "no_such" and rows[1]["status"] == "error"
    assert "未知因子" in rows[1]["errors"]["factor"]
    assert rows[1]["ic"] is None


def test_compare_endpoint_no_klines_is_404(api):
    class Empty:
        async def klines(self, *a, **k):
            return "test", []

    api.app.state.market = Empty()
    r = api.post("/api/factor/compare", json={"code": "600000", "count": 120})
    assert r.status_code == 404
