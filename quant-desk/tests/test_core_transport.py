from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from quant_desk import core  # noqa: E402
from quant_desk.backtest import sample_klines as local_sample_klines  # noqa: E402
from quant_desk.core_transport import (  # noqa: E402
    CoreTransportError,
    call,
    core_mode,
)
from quant_desk.kkcore.app import create_core_app  # noqa: E402
from quant_desk.monitor import explain_alert as local_explain_alert  # noqa: E402


@pytest.fixture
def http_core(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """把门面的 HTTP 通道指向进程内的 kkcore（免起真实端口）。"""
    monkeypatch.setenv("QD_CORE_MODE", "http")
    client = TestClient(create_core_app())

    def fake_call(path: str, payload: dict, timeout: float = 5.0):
        response = client.post(path, json=payload)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["ok"] is True
        return data["result"]

    monkeypatch.setattr(core, "_core_call", fake_call)
    return client


def test_default_mode_is_inproc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    assert core_mode() == "inproc"


def test_call_rejected_in_inproc_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    with pytest.raises(CoreTransportError):
        call("/v1/backtest/sample-klines", {"market": "USHA", "code": "600000"})


def test_call_reports_unreachable_core(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setenv("QD_CORE_URL", "http://127.0.0.1:1")
    with pytest.raises(CoreTransportError):
        call("/v1/backtest/sample-klines", {"market": "USHA", "code": "600000"}, timeout=0.2)


def test_core_health_contract() -> None:
    payload = TestClient(create_core_app()).get("/health").json()
    assert payload["ok"] is True
    assert payload["service"] == "kkcore"
    assert "backtest.sample_klines" in payload["capabilities"]


def test_sample_klines_http_matches_inproc(http_core: TestClient) -> None:
    expected = local_sample_klines("USHA", "600000", 60)
    assert len(expected) == 60
    assert core.sample_klines("USHA", "600000", 60) == expected


def test_explain_alert_http_matches_inproc(http_core: TestClient) -> None:
    alert = {"rule_id": "rule-stop-600000", "symbol": "USHA600000", "level": "P0"}
    rule = {"id": "rule-stop-600000", "type": "stop_loss_hit", "level": "P0",
            "params": {}, "target": "USHA600000"}
    stats = {"pushed_today": 2, "daily_limit": 5, "cooldown_secs": 60}
    expected = local_explain_alert(alert, rule, stats)
    assert core.explain_alert(alert, rule, stats) == expected
