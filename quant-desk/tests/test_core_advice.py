from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quant_desk import core  # noqa: E402
from quant_desk.advice import (  # noqa: E402
    Advice,
    AdviceCreate,
    AdviceDecide,
    AdviceOutcome,
    AdviceStateError,
    AdviceStats,
    Alert,
    AlertCreate,
    StrategySignal,
    StrategySignalCreate,
)
from quant_desk.config import Settings  # noqa: E402
from quant_desk.kkcore.bootstrap import Kernel, default_registry  # noqa: E402


def _kernel(tmp_path: Path) -> Kernel:
    return Kernel(Settings(data_dir=tmp_path))


def _req() -> AdviceCreate:
    return AdviceCreate(
        symbol="600000", side="buy", qty=100, price_ref=10.0, stop_loss=9.0,
        thesis="突破")


def _signal() -> StrategySignalCreate:
    return StrategySignalCreate(
        strategy_id="stg-1", symbol="600000", side="buy", qty=100,
        price_ref=10.0, reason="金叉")


def test_kernel_advice_lifecycle(tmp_path: Path) -> None:
    service = _kernel(tmp_path).advice()
    created = asyncio.run(service.create(_req()))
    assert isinstance(created, Advice)
    assert created.status == "proposed"

    accepted = asyncio.run(
        service.decide(created.id, AdviceDecide(decision="accept")))
    assert accepted.status == "accepted"

    executed = asyncio.run(service.mark_executed(created.id, "coid-1"))
    assert executed.status == "executed"

    outcome = asyncio.run(service.settle(created.id, 3, 11.0))
    assert isinstance(outcome, AdviceOutcome)
    assert outcome.pnl_pct == pytest.approx(10.0)

    stats = asyncio.run(service.stats("month"))
    assert isinstance(stats, AdviceStats)
    assert stats.total == 1


def test_kernel_advice_keeps_sync_hook(tmp_path: Path) -> None:
    """迁移后写发生在 kkcore：上云同步钩子必须挂在这一侧，否则后台建议漏推。"""
    kernel = _kernel(tmp_path)
    service = kernel.advice()
    assert callable(service.store.on_change)

    created = asyncio.run(service.create(_req(), owner_scope="PERSON", owner_id="u1"))
    rows = kernel.sync_outbox().pending(owner_scope="PERSON", owner_id="u1")
    assert [row["row_id"] for row in rows] == [created.id]
    assert rows[0]["table_name"] == "advice"


def test_registry_exposes_advice(tmp_path: Path) -> None:
    registry = default_registry(_kernel(tmp_path))
    assert registry.names() == ["advice", "agent", "ai", "allocation", "backtest",
                                "decay", "memory", "monitor", "plaza", "risk",
                                "run", "strategy", "strategy_control", "trust"]

    registry.open("advice")
    payload = asyncio.run(registry.invoke(
        "advice", "create", [_req().model_dump()], {}))
    assert payload["status"] == "proposed"
    assert payload["symbol"] == "600000"

    stats = asyncio.run(registry.invoke("advice", "stats", ["week"], {}))
    assert stats["total"] == 1


def test_remote_advice_matches_inproc(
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

    service, store = core.make_advice_service(tmp_path / "unused.sqlite3")
    assert store is None
    assert asyncio.run(service.get("adv-missing")) is None

    created = asyncio.run(service.create(_req()))
    assert isinstance(created, Advice)
    assert asyncio.run(service.get(created.id)) == created

    accepted = asyncio.run(
        service.decide(created.id, AdviceDecide(decision="accept")))
    assert accepted.status == "accepted"
    executed = asyncio.run(service.mark_executed(created.id, "coid-remote"))
    assert executed.status == "executed"

    outcome = asyncio.run(service.settle(created.id, 1, 9.5))
    assert outcome.outcome == "loss"
    assert asyncio.run(service.get_outcome(created.id)) == outcome
    assert list(asyncio.run(service.outcomes_for([created.id]))) == [created.id]
    assert [item.advice_id for item in asyncio.run(service.list_outcomes())] == [created.id]

    stats = asyncio.run(service.stats("week"))
    assert isinstance(stats, AdviceStats)
    assert stats.executed == 1
    assert [item.id for item in asyncio.run(service.list(status="executed"))] == [created.id]

    alert = asyncio.run(service.create_alert(AlertCreate(rule_id="r1", message="掉线")))
    assert isinstance(alert, Alert)
    assert asyncio.run(service.ack_alert(alert.id)) is True
    assert asyncio.run(service.get_alert(alert.id)).ack_at is not None
    assert [item.id for item in asyncio.run(service.list_alerts(acked=True))] == [alert.id]
    assert asyncio.run(service.ack_alerts_group(rule_id="r1")) == 0
    assert asyncio.run(service.ack_all_alerts()) == 0

    signal = asyncio.run(service.create_signal(_signal()))
    assert isinstance(signal, StrategySignal)
    assert signal.conflict_status == "converted"
    assert [item.id for item in asyncio.run(service.list_signals(strategy_id="stg-1"))] == [
        signal.id]
    assert asyncio.run(kernel.advice().get(signal.advice_id)) is not None


def test_remote_advice_raises_state_error(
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

    service, _ = core.make_advice_service(tmp_path / "unused.sqlite3")
    created = asyncio.run(service.create(_req()))
    asyncio.run(service.decide(created.id, AdviceDecide(decision="accept")))
    # 状态机拒绝跨进程后要还原成本地异常类，端点才能照旧回 409
    with pytest.raises(AdviceStateError):
        asyncio.run(service.decide(created.id, AdviceDecide(decision="accept")))
