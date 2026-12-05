from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quant_desk import core  # noqa: E402
from quant_desk.config import Settings  # noqa: E402
from quant_desk.kkcore.bootstrap import Kernel, default_registry  # noqa: E402
from quant_desk.trust import TrustStatus  # noqa: E402


def _settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path)


def test_kernel_builds_single_instance(tmp_path: Path) -> None:
    kernel = Kernel(_settings(tmp_path))
    first = kernel.memory()
    assert kernel.memory() is first
    assert kernel.trust().memory is first


def test_kernel_trust_status(tmp_path: Path) -> None:
    status = asyncio.run(Kernel(_settings(tmp_path)).trust().status())
    assert isinstance(status, TrustStatus)
    assert status.current_level in {"L2", "L3"}
    assert isinstance(status.blockers, list)


def test_registry_exposes_trust(tmp_path: Path) -> None:
    registry = default_registry(Kernel(_settings(tmp_path)))
    assert registry.names() == ["advice", "agent", "ai", "allocation", "backtest",
                                "decay", "memory", "monitor", "plaza", "risk",
                                "run", "strategy", "strategy_control", "trust"]
    registry.open("trust")
    payload = asyncio.run(registry.invoke("trust", "status", [], {}))
    assert payload["current_level"] in {"L2", "L3"}
    assert "guardrails" in payload


def test_remote_trust_matches_inproc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kernel = Kernel(_settings(tmp_path))
    expected = asyncio.run(kernel.trust().status())

    registry = default_registry(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", registry.open)
    monkeypatch.setattr(
        core, "_core_rpc",
        lambda handle, method, *args, **kwargs: asyncio.run(
            registry.invoke(handle, method, list(args), dict(kwargs))),
    )

    remote = core.make_trust_service(kernel.settings.risk, None, None)
    assert asyncio.run(remote.status()) == expected
