"""T12/T14：本机远程启停控制（路径 B）的矩阵与幂等。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.strategy import (
    ControlCommand,
    StrategyControlError,
    StrategyControlService,
    StrategyCreate,
    StrategyStore,
    StrategyUpdate,
)


@pytest.fixture
def store(tmp_path: Path) -> StrategyStore:
    s = StrategyStore(tmp_path / "control.db")
    yield s
    s.close()


@pytest.fixture
def ctl(store: StrategyStore) -> StrategyControlService:
    return StrategyControlService(store, cooldown_seconds=0)


def _make(store: StrategyStore, status: str = "live", *,
          scope: str = "GUEST", owner: str = ""):
    s = store.create(
        StrategyCreate(name="双均线", code="x = 1", explanation="赌趋势"),
        owner_scope=scope, owner_id=owner)
    store.update(s.id, StrategyUpdate(status=status))
    return store.get(s.id)


def _run(ctl: StrategyControlService, sid: str, action: str, key: str, *,
         trust: str = "L3", risk: bool = False, scope: str = "GUEST",
         owner: str = "") -> dict:
    return ctl.control(
        sid, ControlCommand(action=action, idempotency_key=key),
        owner_scope=scope, owner_id=owner,
        trust_level=trust, risk_blocked=risk)


def test_stop_records_previous_status_and_version(store, ctl):
    s = _make(store, "live")
    result = _run(ctl, s.id, "stop", "k-stop")
    assert result["from"] == "live"
    assert result["to"] == "stopped"
    assert result["degraded"] is False
    after = store.get(s.id)
    assert after.status == "stopped"
    assert after.status_before_stop == "live"
    assert after.version_before_stop == s.version


@pytest.mark.parametrize("status", ["live", "simulating", "verified"])
def test_stop_allowed_states(store, ctl, status):
    s = _make(store, status)
    assert _run(ctl, s.id, "stop", f"k-{status}")["to"] == "stopped"


def test_stop_from_draft_rejected(store, ctl):
    s = _make(store, "draft")
    with pytest.raises(StrategyControlError) as exc:
        _run(ctl, s.id, "stop", "k-draft")
    assert exc.value.code == "STRATEGY_STATE_INVALID"
    assert exc.value.status_code == 409


def test_start_restores_live_when_trusted(store, ctl):
    s = _make(store, "live")
    _run(ctl, s.id, "stop", "k1")
    result = _run(ctl, s.id, "start", "k2")
    assert result["to"] == "live"
    assert result["degraded"] is False


def test_start_degrades_when_trust_low(store, ctl):
    s = _make(store, "live")
    _run(ctl, s.id, "stop", "k1")
    result = _run(ctl, s.id, "start", "k2", trust="L2", risk=True)
    assert result["to"] == "simulating"
    assert result["degraded"] is True
    assert result["reason"] == "TRUST_BELOW_LIVE"


def test_start_degrades_when_risk_blocked(store, ctl):
    s = _make(store, "live")
    _run(ctl, s.id, "stop", "k1")
    result = _run(ctl, s.id, "start", "k2", trust="L3", risk=True)
    assert result["to"] == "simulating"
    assert result["reason"] == "RISK_BLOCKED"


def test_start_degrades_when_version_changed(store, ctl):
    s = _make(store, "live")
    _run(ctl, s.id, "stop", "k1")
    store.update(s.id, StrategyUpdate(code="x = 2"))
    result = _run(ctl, s.id, "start", "k2")
    assert result["to"] == "simulating"
    assert result["reason"] == "PRECONDITION_FAILED"


def test_start_old_data_without_previous_status(store, ctl):
    s = _make(store, "stopped")
    result = _run(ctl, s.id, "start", "k1")
    assert result["to"] == "simulating"
    assert result["degraded"] is False


def test_start_restores_verified_without_degrade(store, ctl):
    s = _make(store, "verified")
    _run(ctl, s.id, "stop", "k1")
    result = _run(ctl, s.id, "start", "k2", trust="L1", risk=True)
    assert result["to"] == "verified"
    assert result["degraded"] is False


def test_start_from_live_rejected(store, ctl):
    s = _make(store, "live")
    with pytest.raises(StrategyControlError) as exc:
        _run(ctl, s.id, "start", "k1")
    assert exc.value.code == "STRATEGY_STATE_INVALID"


def test_same_idempotency_key_returns_cached_result(store, ctl):
    s = _make(store, "live")
    first = _run(ctl, s.id, "stop", "same-key")
    second = _run(ctl, s.id, "stop", "same-key")
    assert second == first


def test_different_key_within_cooldown_rejected(store):
    ctl = StrategyControlService(store, cooldown_seconds=10)
    s = _make(store, "live")
    _run(ctl, s.id, "stop", "k1")
    with pytest.raises(StrategyControlError) as exc:
        _run(ctl, s.id, "start", "k2")
    assert exc.value.code == "IN_FLIGHT"
    assert exc.value.status_code == 429


def test_owner_mismatch_rejected(store, ctl):
    s = _make(store, "live", scope="PERSON", owner="u-1")
    with pytest.raises(StrategyControlError) as exc:
        _run(ctl, s.id, "stop", "k1", scope="PERSON", owner="u-2")
    assert exc.value.code == "OWNER_MISMATCH"
    assert store.get(s.id).status == "live"


def test_unknown_strategy_and_action(store, ctl):
    with pytest.raises(StrategyControlError) as exc:
        _run(ctl, "strat-404", "stop", "k1")
    assert exc.value.code == "NOT_FOUND"

    s = _make(store, "live")
    with pytest.raises(StrategyControlError) as exc:
        _run(ctl, s.id, "restart", "k2")
    assert exc.value.code == "INVALID_REQUEST"
