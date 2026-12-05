from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quant_desk import core  # noqa: E402
from quant_desk.config import Settings  # noqa: E402
from quant_desk.kkcore.bootstrap import Kernel, default_registry  # noqa: E402


def _kernel(tmp_path: Path) -> Kernel:
    return Kernel(Settings(data_dir=tmp_path))


def test_kernel_plaza_roundtrip(tmp_path: Path) -> None:
    plaza = _kernel(tmp_path).plaza()
    published = plaza.publish(
        name="双均线", description="d", code="print(1)", author="me",
        tags=["ma"], explanation="e", data_requirements={"bar": "daily"})
    assert plaza.get(published.id).name == "双均线"
    assert [item.id for item in plaza.list(source="community")] == [published.id]
    official = plaza.list(source="official")
    assert official and official[0].id.startswith("official-")


def test_kernel_allocation_roundtrip(tmp_path: Path) -> None:
    allocation = _kernel(tmp_path).allocation()
    sa = allocation.set_strategy_allocation("s1", "fixed", fixed_capital=1000.0)
    assert sa.strategy_id == "s1"
    assert allocation.get_allocation("s1").fixed_capital == 1000.0
    assert allocation.get_available_capital("s1") == 1000.0
    assert allocation.summary()["strategies"]["s1"]["method"] == "fixed"


def test_registry_exposes_leaf_services(tmp_path: Path) -> None:
    registry = default_registry(_kernel(tmp_path))
    assert registry.names() == ["advice", "agent", "ai", "allocation", "backtest",
                                "decay", "memory", "monitor", "plaza", "risk",
                                "run", "strategy", "strategy_control", "trust"]

    registry.open("plaza")
    rows = asyncio.run(registry.invoke("plaza", "list", [], {"source": "official"}))
    assert rows and rows[0]["id"].startswith("official-")

    registry.open("allocation")
    summary = asyncio.run(registry.invoke("allocation", "summary", [], {}))
    assert "total_capital" in summary


def test_remote_leaf_services_match_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kernel = _kernel(tmp_path)
    registry = default_registry(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", registry.open)
    monkeypatch.setattr(
        core, "_core_rpc",
        lambda handle, method, *args, **kwargs: asyncio.run(
            registry.invoke(handle, method, list(args), dict(kwargs))),
    )

    plaza = core.make_plaza_service(tmp_path / "unused.sqlite3")
    published = plaza.publish(
        name="跨进程", description="d", code="x", author="me", tags=[], explanation="")
    assert plaza.get(published.id).name == "跨进程"
    assert ([item.id for item in plaza.list(source="official")]
            == [item.id for item in kernel.plaza().list(source="official")])
    plaza.increment_download(published.id)
    assert plaza.get(published.id).downloads == 1
    plaza.close()

    allocation = core.make_allocation_service(tmp_path / "unused.json")
    assert allocation.set_strategy_allocation("s2", "equal", weight=2.0).strategy_id == "s2"
    assert allocation.summary() == kernel.allocation().summary()
    allocation.reset_daily_usage()
    assert allocation.get_available_capital("s2") == kernel.allocation().get_available_capital("s2")
