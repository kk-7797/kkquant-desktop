"""交易费用口径测试：不同账户费率要能算出可解释的佣金/印花税/过户费。"""
from __future__ import annotations

from quant_desk.fees import FeeProfile


def test_default_profile_buy_has_no_stamp_duty():
    fee = FeeProfile().compute(10_000.0, "buy")
    assert fee.commission == 5.0          # 万三=3.00，低于最低 5 元
    assert fee.stamp_duty == 0.0
    assert fee.transfer_fee == 0.10       # 十万分之一
    assert fee.total == 5.10


def test_sell_charges_stamp_duty_and_transfer_fee():
    fee = FeeProfile().compute(10_000.0, "sell")
    assert fee.commission == 5.0
    assert fee.stamp_duty == 10.0         # 千一
    assert fee.transfer_fee == 0.10
    assert fee.total == 15.10


def test_per_account_profile_changes_result():
    low = FeeProfile(commission_rate=0.0001, min_commission=1.0,
                     stamp_duty_rate=0.0005, transfer_fee_rate=0.00001)
    fee = low.compute(100_000.0, "sell")
    assert fee.commission == 10.0         # 万分之一
    assert fee.stamp_duty == 50.0         # 万五
    assert fee.transfer_fee == 1.0
    assert fee.total == 61.0


def test_invalid_rates_fall_back_instead_of_negative_charge():
    profile = FeeProfile(commission_rate=-1, min_commission=-5,
                         stamp_duty_rate=99, transfer_fee_rate=-1).normalized()
    assert profile.commission_rate == 0.0003
    assert profile.min_commission == 0.0
    assert profile.stamp_duty_rate == 0.001
    assert profile.transfer_fee_rate == 0.00001
