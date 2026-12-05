from __future__ import annotations

import sys

import pytest

from quant_desk import core_launcher

PORT = 8795
URL = f"http://127.0.0.1:{PORT}"


def test_inproc_mode_does_not_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    core = core_launcher.ensure()
    assert core.status.mode == "inproc"
    assert core.process is None


def test_autostart_disabled_reports_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setenv("QD_CORE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("QD_CORE_AUTOSTART", "0")
    core = core_launcher.ensure()
    assert core.process is None
    assert core.status.ready is False
    assert "禁用自拉起" in core.status.reason


def test_command_defaults_to_module_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QD_CORE_BIN", raising=False)
    assert core_launcher.command() == [sys.executable, "-m", "quant_desk.kkcore"]


def test_command_prefers_bundled_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QD_CORE_BIN", r"C:\Program Files\KK\kkcore.exe")
    assert core_launcher.command() == [r"C:\Program Files\KK\kkcore.exe"]


def test_missing_binary_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setenv("QD_CORE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("QD_CORE_BIN", r"C:\not-exists\kkcore.exe")
    core = core_launcher.ensure()
    assert core.process is None
    assert core.status.ready is False
    assert "启动失败" in core.status.reason


def test_autostart_starts_kkcore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setenv("QD_CORE_URL", URL)
    monkeypatch.setenv("QD_CORE_PORT", str(PORT))
    monkeypatch.setenv("QD_CORE_START_TIMEOUT", "20")
    monkeypatch.delenv("QD_CORE_BIN", raising=False)
    monkeypatch.delenv("QD_CORE_AUTOSTART", raising=False)

    core = core_launcher.ensure()
    try:
        assert core.status.ready is True, core.status.reason
        assert core.process is not None
    finally:
        core.stop()

    assert core.process is not None
    assert core.process.poll() is not None
