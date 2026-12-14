"""标量公式的手算样例。"""
from __future__ import annotations

import pytest

from quant_desk.calc import (
    STATUS_ERROR,
    STATUS_NOT_MEANINGFUL,
    STATUS_OK,
    consensus_dispersion,
    forward_cagr,
    forward_pe,
    growth_rate,
    pe_ttm_from_parts,
    percentile_rank,
    ratio,
)


def test_growth_rate_simple():
    result = growth_rate(110, 100)
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(0.10)
    assert result.display == "10.00%"


def test_growth_rate_with_nonpositive_base_is_not_meaningful():
    result = growth_rate(50, -10)
    assert result.status == STATUS_NOT_MEANINGFUL
    assert "基期" in result.reason


def test_growth_rate_allows_turnaround_from_tiny_base():
    # 0.01 → 1.00 是真实的百倍增长，不能被"合理范围"卡成错误
    result = growth_rate(1.0, 0.01)
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(99.0)


def test_ratio_is_decimal():
    result = ratio(30, 120)
    assert result.value == pytest.approx(0.25)
    assert result.display == "25.00%"


def test_ratio_with_zero_denominator_is_not_meaningful():
    result = ratio(1, 0)
    assert result.status == STATUS_NOT_MEANINGFUL


def test_pe_ttm_from_same_unit_parts():
    result = pe_ttm_from_parts(120, "亿元", 3, "亿元")
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(40.0)
    assert result.display == "40.00 倍"


def test_pe_ttm_normalizes_mixed_units():
    # 市值给「元」、利润给「亿元」，归一后仍是 40 倍
    result = pe_ttm_from_parts(12_000_000_000, "元", 3, "亿元")
    assert result.value == pytest.approx(40.0)


def test_pe_ttm_rejects_unknown_unit():
    result = pe_ttm_from_parts(120, "亿", 3, "亿元")
    assert result.status == STATUS_ERROR
    assert "单位未知" in result.reason


def test_pe_ttm_loss_making_is_not_meaningful():
    result = pe_ttm_from_parts(120, "亿元", -3, "亿元")
    assert result.status == STATUS_NOT_MEANINGFUL
    assert "亏损" in result.reason


def test_forward_pe_basic():
    result = forward_pe(30, 1.5, price_unit="元", eps_unit="元/股")
    assert result.value == pytest.approx(20.0)


def test_forward_pe_rejects_half_units():
    result = forward_pe(30, 1.5, price_unit="元")
    assert result.status == STATUS_ERROR


def test_forward_cagr_two_years():
    result = forward_cagr(1.0, 1.21, years=2)
    assert result.value == pytest.approx(0.10, abs=1e-9)


def test_forward_cagr_rejects_crossing_zero():
    result = forward_cagr(0.0, 1.0)
    assert result.status == STATUS_NOT_MEANINGFUL


def test_percentile_rank_midpoint():
    result = percentile_rank(list(range(1, 101)), 50)
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(50.0)
    assert result.details["samples"] == 100


def test_percentile_rank_skips_bad_samples():
    # 跳过：None / 字符串 / 布尔 / 0.0 / -3.0，共 5 个
    history = [1.0, None, "x", True, 0.0, -3.0] + list(range(2, 30))
    result = percentile_rank(history, 10)
    assert result.status == STATUS_OK
    assert result.details["skipped"] == 5


def test_percentile_rank_needs_twenty_samples():
    result = percentile_rank(list(range(1, 20)), 10)
    assert result.status == STATUS_NOT_MEANINGFUL
    assert "样本" in result.reason


def test_consensus_dispersion():
    result = consensus_dispersion(0.9, 1.0, 1.2)
    assert result.value == pytest.approx(1.2 / 0.9)
    assert result.details["range_over_mean"] == pytest.approx(0.3)


def test_consensus_dispersion_rejects_inverted_range():
    result = consensus_dispersion(1.2, 1.0, 0.9)
    assert result.status == STATUS_ERROR
