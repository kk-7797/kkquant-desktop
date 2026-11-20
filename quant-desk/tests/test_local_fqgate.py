"""local_fqgate 发现与启动边界（不真的拉起外部程序）。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from quant_desk.relay import local_fqgate as lf


def _make_exe(root: Path, name: str = "FQGate.exe") -> Path:
    exe = root / name
    exe.write_bytes(b"MZ")
    return exe


def test_explicit_env_path_wins(monkeypatch, tmp_path):
    exe = _make_exe(tmp_path, "FQGate-custom.exe")
    monkeypatch.setenv("QD_FQGATE_EXE_PATH", str(exe))
    assert lf.discover_exe() == str(exe)


def test_explicit_env_path_missing_returns_none(monkeypatch, tmp_path):
    monkeypatch.setenv("QD_FQGATE_EXE_PATH", str(tmp_path / "nope.exe"))
    # 显式路径指错时不再回头扫目录：宁可报未找到，也不要拉起别的同名程序
    monkeypatch.setenv("QD_FQGATE_SEARCH_DIRS", "")
    assert lf.discover_exe() is None


def test_search_dirs_nested_layout(monkeypatch, tmp_path):
    install = tmp_path / "FQGate-2.0.7-windows-x64"
    install.mkdir()
    exe = _make_exe(install)
    monkeypatch.delenv("QD_FQGATE_EXE_PATH", raising=False)
    monkeypatch.setenv("QD_FQGATE_SEARCH_DIRS", str(tmp_path))
    assert lf.discover_exe() == str(exe)


def test_search_dirs_ignores_non_fqgate_exe(monkeypatch, tmp_path):
    (tmp_path / "Other.exe").write_bytes(b"MZ")
    monkeypatch.delenv("QD_FQGATE_EXE_PATH", raising=False)
    monkeypatch.setenv("QD_FQGATE_SEARCH_DIRS", str(tmp_path))
    # 兜底目录与注册表要一起隔离：否则装了 FQGate 的机器上这条断言会假失败
    monkeypatch.setattr(lf, "_default_search_dirs", lambda: [])
    monkeypatch.setattr(lf, "_from_registry", lambda: None)
    assert lf.discover_exe() is None


def test_launch_missing_exe_is_false(tmp_path):
    assert lf.launch_fqgate(str(tmp_path / "FQGate.exe")) is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 进程探测")
def test_process_probe_returns_bool():
    assert isinstance(lf.is_fqgate_process_running(), bool)
