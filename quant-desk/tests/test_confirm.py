"""W2-3 确认校验：PIN + 一次性 nonce。"""

from __future__ import annotations

import pytest

from quant_desk.local.confirm import (
    MAX_FAILED_ATTEMPTS,
    ConfirmError,
    ConfirmGuard,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, secs: float) -> None:
        self.now += secs


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def guard(tmp_path, clock: FakeClock) -> ConfirmGuard:
    return ConfirmGuard(tmp_path, clock=clock)


def test_pin_format_is_enforced(guard: ConfirmGuard):
    with pytest.raises(ConfirmError) as exc:
        guard.set_pin("12345")
    assert exc.value.code == "pin_format"
    assert exc.value.status == 422


def test_state_reports_pin_not_set_initially(guard: ConfirmGuard, tmp_path):
    state = guard.state()
    assert state["pin_set"] is False
    assert state["failed_attempts"] == 0
    assert state["locked"] is False
    assert state["nonce_ttl_secs"] == 60
    assert not (tmp_path / "confirm.json").exists()


def test_set_pin_persists_and_hides_plaintext(guard: ConfirmGuard, tmp_path):
    guard.set_pin("246810")
    assert guard.state()["pin_set"] is True
    raw = (tmp_path / "confirm.json").read_text(encoding="utf-8")
    assert "246810" not in raw
    assert '"pin_hash"' in raw


def test_pin_survives_restart(tmp_path, clock: FakeClock):
    ConfirmGuard(tmp_path, clock=clock).set_pin("135790")
    restarted = ConfirmGuard(tmp_path, clock=clock)
    restarted.verify_pin("135790")  # 不抛即通过
    assert restarted.state()["pin_set"] is True


def test_accept_without_pin_set_is_rejected(guard: ConfirmGuard):
    nonce = guard.issue_nonce()["nonce"]
    with pytest.raises(ConfirmError) as exc:
        guard.verify(nonce, "000000")
    assert exc.value.code == "pin_not_set"


def test_nonce_is_single_use(guard: ConfirmGuard):
    guard.set_pin("246810")
    nonce = guard.issue_nonce()["nonce"]
    guard.verify(nonce, "246810")
    with pytest.raises(ConfirmError) as exc:
        guard.verify(nonce, "246810")
    assert exc.value.code == "nonce_reused"


def test_expired_nonce_is_rejected_and_distinguishable(guard: ConfirmGuard, clock: FakeClock):
    guard.set_pin("246810")
    nonce = guard.issue_nonce()["nonce"]
    clock.advance(61)
    with pytest.raises(ConfirmError) as exc:
        guard.verify(nonce, "246810")
    assert exc.value.code == "nonce_expired"
    assert "60 秒" in exc.value.message


def test_never_issued_nonce_is_rejected(guard: ConfirmGuard):
    guard.set_pin("246810")
    with pytest.raises(ConfirmError) as exc:
        guard.verify("not-a-real-nonce", "246810")
    assert exc.value.code == "nonce_unknown"


def test_wrong_pin_consumes_nonce(guard: ConfirmGuard):
    """PIN 输错也作废 nonce：否则同一个 60 秒窗口内可以反复试。"""
    guard.set_pin("246810")
    nonce = guard.issue_nonce()["nonce"]
    with pytest.raises(ConfirmError) as exc:
        guard.verify(nonce, "111111")
    assert exc.value.code == "pin_wrong"
    with pytest.raises(ConfirmError) as exc2:
        guard.verify(nonce, "246810")
    assert exc2.value.code == "nonce_reused"


def test_lockout_after_repeated_wrong_pin(guard: ConfirmGuard, clock: FakeClock):
    guard.set_pin("246810")
    for _ in range(MAX_FAILED_ATTEMPTS):
        with pytest.raises(ConfirmError):
            guard.verify_pin("111111")
    state = guard.state()
    assert state["locked"] is True
    with pytest.raises(ConfirmError) as exc:
        guard.verify_pin("246810")
    assert exc.value.code == "pin_locked"
    clock.advance(61)
    guard.verify_pin("246810")
    assert guard.state()["failed_attempts"] == 0


def test_success_resets_failure_counter(guard: ConfirmGuard):
    guard.set_pin("246810")
    with pytest.raises(ConfirmError):
        guard.verify_pin("111111")
    guard.verify_pin("246810")
    assert guard.state()["failed_attempts"] == 0


def test_nonce_long_enough_to_not_collide(guard: ConfirmGuard):
    guard.set_pin("246810")
    tokens = {guard.issue_nonce()["nonce"] for _ in range(200)}
    assert len(tokens) == 200
    assert all(len(t) >= 24 for t in tokens)
