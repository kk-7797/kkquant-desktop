"""本机受控端（guling-trader）自动接入本机 relay 的配置测试。"""
from __future__ import annotations

import json
from pathlib import Path

from quant_desk.relay import local_trader as lt


def _make_exe(tmp_path: Path) -> str:
    exe = tmp_path / "guling-trader.exe"
    exe.write_bytes(b"")
    return str(exe)


def _write_config(exe: str, payload: dict) -> Path:
    path = lt.trader_config_path(exe)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_ensure_endpoint_points_null_to_local_relay(tmp_path: Path):
    exe = _make_exe(tmp_path)
    path = _write_config(exe, {"device_id": "dev-1", "ws_endpoint": None})

    changed, value = lt.ensure_trader_endpoint(exe, 18788)

    assert changed is True
    assert value == "127.0.0.1:18788"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["ws_endpoint"] == "127.0.0.1:18788"
    # 不能破坏 trader 的其他配置（设备身份等）
    assert saved["device_id"] == "dev-1"


def test_ensure_endpoint_replaces_cloud_endpoint(tmp_path: Path):
    exe = _make_exe(tmp_path)
    _write_config(exe, {"ws_endpoint": "wss://mcp.guling.pro/api/trader-tunnel"})

    changed, value = lt.ensure_trader_endpoint(exe, 18788)

    assert changed is True
    assert value == "127.0.0.1:18788"


def test_ensure_endpoint_keeps_existing_local_endpoint(tmp_path: Path):
    exe = _make_exe(tmp_path)
    _write_config(exe, {"ws_endpoint": "ws://localhost:18788/api/trader-tunnel"})

    changed, value = lt.ensure_trader_endpoint(exe, 18788)

    assert changed is False
    assert value == "ws://localhost:18788/api/trader-tunnel"


def test_ensure_endpoint_rejects_wrong_port(tmp_path: Path):
    exe = _make_exe(tmp_path)
    _write_config(exe, {"ws_endpoint": "127.0.0.1:9999"})

    changed, value = lt.ensure_trader_endpoint(exe, 18788)

    assert changed is True
    assert value == "127.0.0.1:18788"


def test_ensure_endpoint_leaves_broken_config_untouched(tmp_path: Path):
    exe = _make_exe(tmp_path)
    path = lt.trader_config_path(exe)
    path.parent.mkdir(parents=True)
    path.write_text("not-json", encoding="utf-8")

    changed, value = lt.ensure_trader_endpoint(exe, 18788)

    assert changed is False
    assert value == ""
    assert path.read_text(encoding="utf-8") == "not-json"


def test_ensure_endpoint_creates_config_when_missing(tmp_path: Path):
    exe = _make_exe(tmp_path)

    changed, value = lt.ensure_trader_endpoint(exe, 18788)

    assert changed is True
    assert value == "127.0.0.1:18788"
    saved = json.loads(lt.trader_config_path(exe).read_text(encoding="utf-8"))
    assert saved == {"ws_endpoint": "127.0.0.1:18788"}


def test_relay_port_prefers_runtime_injected(monkeypatch):
    monkeypatch.setenv("KK_LOCAL_AI_PORT", "19999")
    monkeypatch.setenv("QD_RELAY_PORT", "18788")

    assert lt.relay_port() == 19999
    assert lt.relay_endpoint() == "127.0.0.1:19999"


def test_relay_endpoint_maps_wildcard_host(monkeypatch):
    monkeypatch.delenv("KK_LOCAL_AI_PORT", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setenv("QD_RELAY_PORT", "18788")
    monkeypatch.setenv("QD_RELAY_HOST", "0.0.0.0")

    assert lt.relay_endpoint() == "127.0.0.1:18788"
