"""/api/runtime/providers 本机 Provider 快照契约（P1）。"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.clients.market import MarketService


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def _market(health: object) -> MarketService:
    return MarketService(
        SimpleNamespace(
            health=AsyncMock(return_value=health),
            quote=AsyncMock(return_value={}),
            klines=AsyncMock(return_value=[]),
        )
    )


def test_runtime_providers_reports_both_providers(client: TestClient) -> None:
    client.app.state.market = _market({"status": "ok"})
    client.app.state.kktrade = SimpleNamespace(
        health=AsyncMock(return_value={"status": "ok"})
    )

    resp = client.get("/api/runtime/providers")

    assert resp.status_code == 200
    body = resp.json()
    assert body["market"]["status"] == "AVAILABLE"
    assert body["execution"]["status"] == "LIVE_READY"


def test_endpoints_get_returns_current_urls(client: TestClient) -> None:
    client.app.state.kkdate = SimpleNamespace(base_url="http://127.0.0.1:8787")
    client.app.state.kktrade = SimpleNamespace(
        cfg=SimpleNamespace(base_url="http://127.0.0.1:17800")
    )

    resp = client.get("/api/runtime/endpoints")

    assert resp.status_code == 200
    body = resp.json()
    assert body["kkdate_url"] == "http://127.0.0.1:8787"
    assert body["defaults"]["kktrade_url"] == "http://127.0.0.1:17800"


def test_endpoints_post_rejects_remote_url(client: TestClient) -> None:
    resp = client.post(
        "/api/runtime/endpoints", json={"kkdate_url": "http://example.invalid:8787"}
    )
    assert resp.status_code == 400
    assert "回环" in resp.json()["detail"]


def test_runtime_providers_degrades_instead_of_500(client: TestClient) -> None:
    client.app.state.market = _market({"status": "degraded"})
    client.app.state.kktrade = SimpleNamespace(
        health=AsyncMock(side_effect=RuntimeError("connection refused"))
    )

    resp = client.get("/api/runtime/providers")

    assert resp.status_code == 200
    body = resp.json()
    assert body["market"]["status"] == "DEGRADED"
    assert body["execution"]["status"] == "UNAVAILABLE"
    assert "connection refused" in body["execution"]["detail"]
