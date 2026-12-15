"""/api/market/identity：把「这台机器上是谁」登记给行情客户端。"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quant_desk.api.routers import market
from quant_desk.clients.kkdate import CLIENT_LABEL, KKDateClient, header_value


def _app() -> tuple[FastAPI, KKDateClient]:
    app = FastAPI()
    app.include_router(market.router)
    client = KKDateClient("http://kkdate.test")
    app.state.fqgate = client
    return app, client


def test_identity_sets_and_clears_account() -> None:
    app, client = _app()
    http = TestClient(app)

    body = http.post("/api/market/identity", json={"account": "zhang", "token": "tk"}).json()
    assert body == {"ok": True, "account": "zhang", "token": True}
    headers = client._headers()
    assert headers["X-KKDate-Account"] == "zhang"
    assert headers["X-KKDate-Token"] == "tk"
    # 账号换人，终端不变
    assert headers["X-KKDate-Client"] == header_value(CLIENT_LABEL)

    body = http.post("/api/market/identity", json={"account": ""}).json()
    assert body == {"ok": True, "account": "", "token": False}
    assert "X-KKDate-Account" not in client._headers()
    assert "X-KKDate-Token" not in client._headers()
