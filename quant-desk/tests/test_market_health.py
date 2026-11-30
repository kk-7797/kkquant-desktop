"""/api/market/health 行情健康降级契约。

红线条：FQGate 不可达时接口返回 online=false 与错误说明，而不是抛 500；
成功时补齐 online / base_url 默认值。不起 lifespan，fqgate 走替身。
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.clients import FQGateUnavailable


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    return TestClient(app)


def _fqgate(health: object, *, base_url: str = "http://gw.test") -> SimpleNamespace:
    return SimpleNamespace(base_url=base_url, health=AsyncMock(return_value=health))


def test_health_success_dict_gets_default_online_and_base_url(client: TestClient) -> None:
    client.app.state.fqgate = _fqgate({"loggedIn": True, "sessions": 2})

    resp = client.get("/api/market/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["online"] is True
    assert body["base_url"] == "http://gw.test"
    assert body["loggedIn"] is True
    assert body["sessions"] == 2


def test_health_success_non_dict_is_wrapped_in_raw(client: TestClient) -> None:
    client.app.state.fqgate = _fqgate("plain-text")

    resp = client.get("/api/market/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["raw"] == "plain-text"
    assert body["online"] is True


def test_health_unavailable_returns_online_false_instead_of_500(client: TestClient) -> None:
    client.app.state.fqgate = SimpleNamespace(
        base_url="http://gw.test",
        health=AsyncMock(side_effect=FQGateUnavailable("connection refused")),
    )

    resp = client.get("/api/market/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["online"] is False
    assert "connection refused" in body["error"]
    assert body["base_url"] == "http://gw.test"
