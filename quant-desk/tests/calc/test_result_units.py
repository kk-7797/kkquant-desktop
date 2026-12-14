"""信封与单位的基础规则。"""
from __future__ import annotations

import pytest

from quant_desk.calc import (
    STATUS_ERROR,
    STATUS_NOT_MEANINGFUL,
    STATUS_OK,
    CalcError,
    as_number,
    ok,
    to_base,
)
from quant_desk.calc.display import format_value


def test_ok_carries_value_unit_and_display():
    result = ok(0.1234, "小数")
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(0.1234)
    assert result.display == "12.34%"


def test_ok_rejects_non_finite_result():
    result = ok(float("inf"), "倍")
    assert result.status == STATUS_ERROR
    assert result.details["kind"] == "nonfinite_output"


def test_ok_rejects_non_finite_nested_in_details():
    result = ok(1.0, "倍", details={"curve": [1.0, float("nan")]})
    assert result.status == STATUS_ERROR
    assert result.details["kind"] == "nonfinite_output"


def test_not_meaningful_has_no_value_and_keeps_reason():
    from quant_desk.calc import not_meaningful

    result = not_meaningful("分母 ≤ 0", unit="倍")
    assert result.status == STATUS_NOT_MEANINGFUL
    assert result.value is None
    assert result.reason == "分母 ≤ 0"


def test_as_number_rejects_bool():
    with pytest.raises(CalcError) as excinfo:
        as_number("现值", True)
    assert "布尔" in str(excinfo.value)


def test_as_number_rejects_string():
    with pytest.raises(CalcError):
        as_number("现值", "12.3")


def test_to_base_scales_to_yuan():
    assert to_base("市值", 120, "亿元") == pytest.approx(12_000_000_000)
    assert to_base("市值", 3, "万元") == pytest.approx(30_000)
    assert to_base("市值", 7, "元") == pytest.approx(7)


def test_to_base_rejects_unknown_unit():
    with pytest.raises(CalcError) as excinfo:
        to_base("市值", 120, "亿")
    assert "单位未知" in str(excinfo.value)


def test_format_value_money_scales():
    assert format_value(12_000_000_000, "元") == "120.00 亿元"
    assert format_value(3_200_000, "元") == "320.00 万元"
    assert format_value(987.6, "元") == "987.60 元"


def test_format_value_other_units():
    assert format_value(37.3977, "倍") == "37.40 倍"
    assert format_value(1.5, "元/股") == "1.50 元/股"
    assert format_value(0.0625, "小数") == "6.25%"
    assert format_value(88.0, "%") == "88.00%"
    assert format_value(3, "期") == "3 期"
