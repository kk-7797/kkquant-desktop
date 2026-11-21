"""能力解锁状态：2026-11-20 起取消兑换，功能恒可用。

历史（已废）：单机模式用「打赏发兑换码」解锁实盘与风控强平。用户要求取消全部兑换门槛后，
``RewardStore`` 的查询恒为已解锁，``redeem`` 只保留接口形状、不再校验兑换码。
"""
from __future__ import annotations

from pathlib import Path

from quant_desk.rewards import REWARD_FEATURES, RewardStore


def test_known_features_are_always_unlocked(tmp_path: Path) -> None:
    store = RewardStore(tmp_path / "reward.db")
    assert store.is_unlocked("live_trading") is True
    assert store.is_unlocked("risk_control") is True


def test_unknown_feature_still_false(tmp_path: Path) -> None:
    """拼错的功能键不能因为"取消兑换"被误判成已解锁。"""
    store = RewardStore(tmp_path / "reward.db")
    assert store.is_unlocked("live_tradng") is False


def test_status_reports_all_unlocked(tmp_path: Path) -> None:
    status = RewardStore(tmp_path / "reward.db").status()
    assert set(status["unlocked"]) == set(REWARD_FEATURES)
    assert all(v is True for v in status["unlocked"].values())
    assert all(item["unlocked"] is True for item in status["features"])


def test_redeem_keeps_shape_without_code_check(tmp_path: Path) -> None:
    """旧调用仍可传任意 code：不再校验、直接返回全部已解锁。"""
    store = RewardStore(tmp_path / "reward.db")
    result = store.redeem("NOT-A-CODE")
    assert result["ok"] is True
    assert set(result["unlocked"]) == set(REWARD_FEATURES)
    assert store.is_unlocked("live_trading") is True


def test_status_is_stable_across_instances(tmp_path: Path) -> None:
    db = tmp_path / "reward.db"
    RewardStore(db).redeem("KK-RISK-2026")
    status = RewardStore(db).status()
    assert status["unlocked"]["risk_control"] is True
    assert status["unlocked"]["live_trading"] is True
