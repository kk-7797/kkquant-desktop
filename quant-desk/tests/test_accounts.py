"""账户「是否真的绑定过实盘」判定。

这块判定直接决定 system_degraded 的期望值：占位账户（新建时默认 enabled、
account_no 为空）被当成"配置过实盘账户"，会让没装 guling-trader 的机器
永久命中 P0「受控端 离线」。
"""
from __future__ import annotations

from pathlib import Path

from quant_desk.accounts import Account, AccountService


def _svc(tmp_path: Path) -> AccountService:
    return AccountService(tmp_path / "accounts.json")


def test_placeholder_account_is_not_live(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="测试", broker="同花顺", account_no=""))
    assert svc.list()                      # 配置里有账户
    assert svc.has_live_account() is False  # 但没有真正绑定


def test_bound_account_is_live(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="主账户", broker="同花顺",
                    account_no="88888888"))
    assert svc.has_live_account() is True


def test_disabled_bound_account_is_not_live(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="主账户", broker="同花顺",
                    account_no="88888888", enabled=False))
    assert svc.has_live_account() is False


def test_account_fee_profile_defaults_and_persistence(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="主账户"))
    profile = svc.get(1).fee_profile()
    assert profile.commission_rate == 0.0003
    assert profile.min_commission == 5.0
    assert profile.stamp_duty_rate == 0.001
    assert profile.transfer_fee_rate == 0.00001

    svc.update(1, commission_rate=0.0001, min_commission=1,
               stamp_duty_rate=0.0005, transfer_fee_rate=0.00002)
    reloaded = AccountService(tmp_path / "accounts.json").get(1)
    assert reloaded is not None
    assert reloaded.fee_profile().commission_rate == 0.0001
    assert reloaded.fee_profile().min_commission == 1.0
    assert reloaded.fee_profile().stamp_duty_rate == 0.0005
    assert reloaded.fee_profile().transfer_fee_rate == 0.00002


def test_account_fee_update_rejects_negative_and_absurd_values(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="主账户"))
    svc.update(1, commission_rate=-1, min_commission=-3,
               stamp_duty_rate=9, transfer_fee_rate="bad")
    account = svc.get(1)
    assert account.commission_rate == 0.0003  # 非法值跳过，保留原费率
    assert account.min_commission == 0.0
    assert account.stamp_duty_rate == 0.001
    assert account.transfer_fee_rate == 0.00001  # 非法值跳过，保留原值
