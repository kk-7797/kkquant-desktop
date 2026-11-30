"""/api/strategy-risk/{strategy_id} 状态查询 HTTP 契约。

分支：策略未配置风控闸门时返回「未配置」文案；已配置时透传闸门 status 快照。
不起 lifespan，gates 字典直接注入 app.state。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.strategy_risk import StrategyRiskConfig, StrategyRiskGate


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    app.state.strategy_risk_gates = {}
    return TestClient(app)


def test_unconfigured_strategy_returns_placeholder(client: TestClient) -> None:
    resp = client.get("/api/strategy-risk/s999")

    assert resp.status_code == 200
    body = resp.json()
    assert body["strategy_id"] == "s999"
    assert body["status"] == "未配置策略级风控"


def test_configured_strategy_returns_gate_snapshot(client: TestClient) -> None:
    client.app.state.strategy_risk_gates["s1"] = StrategyRiskGate(StrategyRiskConfig())

    resp = client.get("/api/strategy-risk/s1")

    assert resp.status_code == 200
    body = resp.json()
    assert body["strategy_id"] == "s1"
    status = body["status"]
    assert status["daily_value"] == 0
    assert status["daily_signals"] == 0
    assert status["positions"] == 0
    assert "cooling_down" in status
