"""打赏解锁：兑换码校验与状态持久化。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.rewards import RewardError, RewardStore


def test_redeem_live_code_unlocks_only_live(tmp_path: Path) -> None:
    store = RewardStore(tmp_path / "reward.db")
    assert store.is_unlocked("live_trading") is False
    assert store.is_unlocked("risk_control") is False

    result = store.redeem(" kk-live-2026 ")

    assert result["unlocked"] == ["live_trading"]
    assert store.is_unlocked("live_trading") is True
    assert store.is_unlocked("risk_control") is False


def test_redeem_all_code_unlocks_both(tmp_path: Path) -> None:
    store = RewardStore(tmp_path / "reward.db")
    store.redeem("KK-ALL-2026")
    assert store.is_unlocked("live_trading") is True
    assert store.is_unlocked("risk_control") is True


def test_redeem_invalid_code_raises(tmp_path: Path) -> None:
    store = RewardStore(tmp_path / "reward.db")
    with pytest.raises(RewardError):
        store.redeem("NOT-A-CODE")
    assert store.is_unlocked("live_trading") is False


def test_status_survives_new_instance(tmp_path: Path) -> None:
    db = tmp_path / "reward.db"
    RewardStore(db).redeem("KK-RISK-2026")
    status = RewardStore(db).status()
    assert status["unlocked"]["risk_control"] is True
    assert status["unlocked"]["live_trading"] is False
