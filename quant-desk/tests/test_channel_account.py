"""通道账户快照与全通道协议状态的 HTTP 层契约测试。

覆盖既有单元测试（trading/registry、pre gate）未触达的路由映射：
- ``/api/channel/account``：统一 kktrade 走 summary 直传、未知通道 400；
- ``/api/trade-channels``：registry.probe_all 结果逐条装配 enablement（token 缺失 /
  allow_live 未开 / PreGate 未就绪 → blocker 码）。

不起 lifespan，全部依赖通过 app.state 注入替身。
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app


def _result(*, ok: bool, data: dict, message: str = "", code: str = "") -> SimpleNamespace:
    return SimpleNamespace(ok=ok, data=data, message=message, code=code)


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    app.state.settings = SimpleNamespace(
        api=SimpleNamespace(channel_token=""),
        risk=SimpleNamespace(dry_run=True),
    )
    app.state.fqgate_trade = SimpleNamespace(cfg=SimpleNamespace(allow_live=False))
    return TestClient(app)


def test_fqgate_summary_is_passed_through(client: TestClient) -> None:
    client.app.state.fqgate_trade = SimpleNamespace(
        summary=AsyncMock(return_value=_result(
            ok=True, data={"loggedIn": True, "availableAmount": 88_888.0, "accountNo": "*12z"}))
    )

    resp = client.get("/api/channel/account", params={"channel": "kktrade"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["channel"] == "kktrade"
    assert body["account"] == {"loggedIn": True, "availableAmount": 88_888.0, "accountNo": "*12z"}


def test_unknown_channel_is_400(client: TestClient) -> None:
    resp = client.get("/api/channel/account", params={"channel": "qmt"})

    assert resp.status_code == 400


def test_trade_channels_assembles_enablement_per_channel(client: TestClient) -> None:
    channels = [
        {"spec": {"code": "kktrade"}, "pregate": {"status": "not_available", "block_reason": "无客户端"},
         "contract_gate_enforced": True},
        {"spec": {"code": "guling"}, "pregate": {"status": "ready"},
         "contract_gate_enforced": False},
    ]
    client.app.state.channel_registry = SimpleNamespace(
        probe_all=AsyncMock(return_value=channels)
    )

    resp = client.get("/api/trade-channels", params={"force": "true"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    by_code = {ch["spec"]["code"]: ch for ch in body["channels"]}

    fqgate = by_code["kktrade"]["enablement"]
    assert fqgate["ready"] is False
    assert "token_missing" in fqgate["blocker_codes"]
    assert "allow_live_off" in fqgate["blocker_codes"]
    assert "pregate_blocked" in fqgate["blocker_codes"]

    guling = by_code["guling"]["enablement"]
    assert guling["ready"] is True
    assert guling["blockers"] == []
