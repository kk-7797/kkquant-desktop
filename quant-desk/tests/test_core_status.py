from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from quant_desk.api.app import create_app  # noqa: E402
from quant_desk.core_status import CoreStatus, probe  # noqa: E402


def test_probe_defaults_to_inproc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    status = probe()
    assert status.mode == "inproc"
    assert status.ready is True


def test_probe_http_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setenv("QD_CORE_URL", "http://127.0.0.1:1")
    status = probe(timeout=0.2)
    assert status.mode == "http"
    assert status.ready is False
    assert status.reason


def test_health_reports_core_backend() -> None:
    with TestClient(create_app()) as client:
        payload = client.get("/api/health?force=true").json()
    assert payload["core_backend"]["mode"] == "inproc"
    assert payload["core_backend"]["ready"] is True


def test_write_blocked_when_core_unavailable() -> None:
    app = create_app()
    app.state.core_status = CoreStatus("http", False, "内核服务不可达")
    response = TestClient(app).post("/api/anything")
    assert response.status_code == 503
    assert response.json()["code"] == "CORE_UNAVAILABLE"


def test_read_allowed_when_core_unavailable() -> None:
    app = create_app()
    app.state.core_status = CoreStatus("http", False, "内核服务不可达")
    response = TestClient(app).get("/api/does-not-exist")
    assert response.status_code == 404
