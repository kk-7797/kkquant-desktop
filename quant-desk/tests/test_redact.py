"""P8 日志脱敏：账户号留后四位、金额只留量级、密钥不可回读。"""
from __future__ import annotations

import pytest

from quant_desk.local.redact import mask_account, mask_amount, mask_secret, redact_mapping


def test_mask_account_keeps_last_four_only():
    assert mask_account("6222021234567890") == "****7890"
    assert mask_account("6222-0212-3456") == "****3456"   # 分隔符先剥掉
    # 短号不保留任何位：4 位以内保留后四位等于没脱敏
    assert mask_account("1234") == "****"
    assert mask_account("") == "—"


def test_mask_account_hides_length():
    # 星号数量固定：不能从星号个数反推账号长度
    assert len(mask_account("123456789")) == len(mask_account("1234567890123456"))


def test_mask_amount_gives_magnitude_not_number():
    assert mask_amount(0) == "0"
    assert mask_amount(3200) == "小额"
    assert mask_amount(128_000) == "万元级"
    assert mask_amount(2_500_000) == "百万元级"
    assert mask_amount(1.2e8) == "亿元级"
    assert mask_amount("bad") == "**"
    assert mask_amount(-5000) == "小额"      # 只看绝对值


def test_mask_secret_keeps_tail_for_identification():
    assert mask_secret("sk-live-abcdef123456") == "****3456"
    assert mask_secret("short") == "****"


def test_redact_mapping_by_key_name():
    raw = {"account_no": "6222021234567890", "cash": 123456.78,
           "api_key": "sk-live-abcdef123456", "symbol": "600000"}
    out = redact_mapping(raw)
    assert out["account_no"] == "****7890"
    assert out["cash"] == "万元级"
    assert out["api_key"] == "****3456"
    assert out["symbol"] == "600000"        # 不相关字段保持原值
