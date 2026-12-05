from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quant_desk import core  # noqa: E402
from quant_desk.config import Settings  # noqa: E402
from quant_desk.kkcore.bootstrap import Kernel, default_registry  # noqa: E402
from quant_desk.strategy import (  # noqa: E402
    BacktestExplanation,
    ControlCommand,
    ItemRollbackResult,
    Strategy,
    StrategyBacktest,
    StrategyControlError,
    StrategyCreate,
    StrategyStateError,
    StrategyUpdate,
    StrategyVersion,
    VersionDiff,
)

_NAMES = ["advice", "agent", "ai", "allocation", "backtest", "decay", "memory",
          "monitor", "plaza", "risk", "run", "strategy", "strategy_control", "trust"]


def _kernel(tmp_path: Path) -> Kernel:
    return Kernel(Settings(data_dir=tmp_path))


def _req() -> StrategyCreate:
    return StrategyCreate(
        name="双均线", code="def on_bar(ctx):\n    pass\n",
        params={"fast": 5, "slow": 20}, explanation="趋势跟随")


def test_kernel_strategy_lifecycle(tmp_path: Path) -> None:
    service = _kernel(tmp_path).strategy()
    created = asyncio.run(service.create(_req()))
    assert isinstance(created, Strategy)
    assert created.status == "draft"
    assert asyncio.run(service.get_owner(created.id)) == ("GUEST", "")

    renamed = asyncio.run(service.update(
        created.id, StrategyUpdate(name="双均线 v2", params={"fast": 8})))
    assert renamed is not None and renamed.name == "双均线 v2"

    verified = asyncio.run(service.transition_status(created.id, "verified"))
    assert verified.status == "verified"

    versions = asyncio.run(service.list_versions(created.id))
    assert isinstance(versions[0], StrategyVersion)
    assert asyncio.run(service.get_version(created.id, 1)) is not None

    backtest = asyncio.run(service.save_backtest(
        created.id, "USHA", "600000", 250,
        {"trades": {"win_rate": 62.5}, "max_drawdown_pct": 8.0}))
    assert isinstance(backtest, StrategyBacktest)
    assert [item.id for item in asyncio.run(service.list_backtests(created.id))] == [
        backtest.id]
    explanation = asyncio.run(service.explain_backtest(created.id))
    assert isinstance(explanation, BacktestExplanation)
    assert explanation.strategy_id == created.id

    assert asyncio.run(service.delete(created.id)) is True
    assert asyncio.run(service.get(created.id)) is None


def test_kernel_strategy_control(tmp_path: Path) -> None:
    kernel = _kernel(tmp_path)
    service = kernel.strategy()
    control = kernel.strategy_control()
    created = asyncio.run(service.create(_req()))
    asyncio.run(service.transition_status(created.id, "verified"))

    stopped = control.control(
        created.id, ControlCommand(action="stop", idempotency_key="k1"),
        owner_scope="GUEST", owner_id="")
    assert stopped["to"] == "stopped"

    cached = control.control(
        created.id, ControlCommand(action="stop", idempotency_key="k1"),
        owner_scope="GUEST", owner_id="")
    assert cached == stopped

    with pytest.raises(StrategyControlError) as cooldown:
        control.control(
            created.id, ControlCommand(action="start", idempotency_key="k2"),
            owner_scope="GUEST", owner_id="")
    assert cooldown.value.status_code == 429

    with pytest.raises(StrategyControlError) as forbidden:
        control.control(
            created.id, ControlCommand(action="start", idempotency_key="k3"),
            owner_scope="PERSON", owner_id="u2")
    assert forbidden.value.code == "OWNER_MISMATCH"


def test_registry_exposes_strategy(tmp_path: Path) -> None:
    registry = default_registry(_kernel(tmp_path))
    assert registry.names() == _NAMES

    registry.open("strategy")
    payload = asyncio.run(registry.invoke(
        "strategy", "create", [_req().model_dump()], {}))
    assert payload["status"] == "draft"
    assert asyncio.run(registry.invoke(
        "strategy", "get_owner", [payload["id"]], {})) == ["GUEST", ""]

    registry.open("strategy_control")
    assert asyncio.run(registry.invoke(
        "strategy", "transition_status", [payload["id"], "verified"], {})
    )["status"] == "verified"
    result = asyncio.run(registry.invoke(
        "strategy_control", "control",
        [payload["id"], {"action": "stop", "idempotency_key": "rpc-1"}],
        {"owner_scope": "GUEST", "owner_id": ""}))
    assert result["to"] == "stopped"


def test_remote_strategy_matches_inproc(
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

    service, store = core.make_strategy_service(tmp_path / "unused.sqlite3")
    assert store is None
    assert asyncio.run(service.get("stg-missing")) is None

    created = asyncio.run(service.create(_req()))
    assert isinstance(created, Strategy)
    assert asyncio.run(service.get_owner(created.id)) == ("GUEST", "")
    assert [item.id for item in asyncio.run(service.list())] == [created.id]

    updated = asyncio.run(service.update(
        created.id, StrategyUpdate(code="def on_bar(ctx):\n    return 1\n",
                                   params={"fast": 8}, replace_params=True)))
    assert updated is not None and updated.version == 2
    diff = asyncio.run(service.diff_versions(created.id, 1))
    assert isinstance(diff, VersionDiff)

    expected_rollback = asyncio.run(
        kernel.strategy().rollback_items(created.id, 1, ["fast"]))
    rolled = asyncio.run(service.rollback_items(created.id, 1, ["fast"]))
    assert isinstance(rolled, ItemRollbackResult)
    assert rolled == expected_rollback

    assert asyncio.run(service.transition_status(created.id, "verified")).status == "verified"
    with pytest.raises(StrategyStateError):
        asyncio.run(service.transition_status(created.id, "live"))

    linked = asyncio.run(service.link_to_cloud(created.id, "cloud-1", 3))
    assert linked is not None and linked.storage_state == "cloud_linked"
    assert asyncio.run(service.unlink_from_cloud(created.id)).run_target == "local"

    backtest = asyncio.run(service.save_backtest(
        created.id, "USHA", "600000", 120, {"trades": {"win_rate": 55.0}}))
    assert isinstance(backtest, StrategyBacktest)
    assert asyncio.run(service.list_backtests(created.id))[0].id == backtest.id
    assert isinstance(asyncio.run(service.explain_backtest(created.id)),
                      BacktestExplanation)

    control = core.make_strategy_control_service(None)
    stopped = control.control(
        created.id, ControlCommand(action="stop", idempotency_key="http-1"),
        owner_scope="GUEST", owner_id="")
    assert stopped["to"] == "stopped"
    with pytest.raises(StrategyControlError) as forbidden:
        control.control(
            created.id, ControlCommand(action="start", idempotency_key="http-2"),
            owner_scope="PERSON", owner_id="u2")
    assert forbidden.value.status_code == 403
    assert forbidden.value.code == "OWNER_MISMATCH"

    assert asyncio.run(service.delete(created.id)) is True
