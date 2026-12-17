"""横截面因子 API（P3 深化）：路由接线、多标的取数、失败显性。"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.data.registry import DataRegistry
from quant_desk.data.store import DataStore


class UniverseGateway:
    """每只 code 用不同斜率 → 截面动量排序稳定、IC 正。"""

    async def health(self):
        return {"connected": True}

    async def klines(self, market, code, count=500, interval="day", **kwargs):
        try:
            slope = 0.5 * (int(code) % 10 + 1)
        except ValueError:
            slope = 0.5
        start = date(2024, 1, 1)
        bars = [
            {"date": (start + timedelta(days=i)).isoformat(),
             "open": 100.0 + slope * i + 0.3 * i * i,
             "high": 100.0 + slope * i + 0.3 * i * i,
             "low": 100.0 + slope * i + 0.3 * i * i,
             "close": 100.0 + slope * i + 0.3 * i * i,
             "volume": 1_000_000}
            for i in range(min(int(count), 140))
        ]
        return "test", bars


@pytest.fixture()
def api(tmp_path: Path):
    app = create_app()
    store = DataStore(tmp_path / "qd.sqlite3")
    registry = DataRegistry(tmp_path / "qd.sqlite3", store=store)
    app.state.data_store = store
    app.state.data_registry = registry
    app.state.market = UniverseGateway()
    client = TestClient(app)
    try:
        yield client
    finally:
        store.close()
        registry.close()


def _payload(count=120, codes=None):
    return {
        "codes": codes or [f"60000{i}" for i in range(1, 9)],
        "factor": "momentum", "count": count, "horizon": 3,
    }


def test_cross_section_ic_endpoint(api):
    r = api.post("/api/factor/cross-section/ic", json=_payload())
    assert r.status_code == 200
    body = r.json()
    assert "error" not in body, body
    assert body["ic_mean"] > 0
    assert body["requestedCodes"] == 8
    assert body["availableCodes"] == 8
    assert body["failures"] == []


def test_cross_section_report_endpoint(api):
    r = api.post("/api/factor/cross-section/report", json=_payload(codes=[f"60000{i}" for i in range(1, 11)]))
    assert r.status_code == 200
    body = r.json()
    assert "ic" in body and "layered" in body
    assert "error" not in body["ic"]


def test_cross_section_partial_failure_is_visible(api):
    """一只标的取数失败 → failures 显式列出，不静默丢标的；其余照常。"""
    class Partial(UniverseGateway):
        async def klines(self, market, code, count=500, interval="day", **kwargs):
            if code == "600001":
                return "test", []
            return await super().klines(market, code, count, interval, **kwargs)

    api.app.state.market = Partial()
    r = api.post("/api/factor/cross-section/ic", json=_payload())
    assert r.status_code == 200
    body = r.json()
    assert body["availableCodes"] == 7
    assert any(f["code"] == "600001" for f in body["failures"])


def test_cross_section_too_few_codes_is_visible(api):
    r = api.post("/api/factor/cross-section/ic", json=_payload(codes=["600001", "600002"]))
    assert r.status_code == 200
    assert "error" in r.json()  # 截面样本不足，响应体显性报错而非 500
