"""公告日反应与业绩超预期的手算样例。"""
from __future__ import annotations

import pytest

from quant_desk.calc import (
    STATUS_ERROR,
    STATUS_NOT_MEANINGFUL,
    STATUS_OK,
    earnings_reaction,
    earnings_surprise,
)

_BARS = [
    {"date": "2025-01-02", "close": 100.0},
    {"date": "2025-01-03", "close": 110.0},
    {"date": "2025-01-06", "close": 121.0},
    {"date": "2025-01-07", "close": 121.0},
    {"date": "2025-01-08", "close": 133.1},
    {"date": "2025-01-09", "close": 133.1},
]


def test_before_open_reaction_uses_same_day():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-01-03", "timing": "before_open"},
        {"id": "e2", "date": "2025-01-06", "timing": "before_open"},
        {"id": "e3", "date": "2025-01-07", "timing": "before_open"},
    ])
    assert result.status == STATUS_OK
    rows = {row["reaction_date"]: row for row in result.details["reactions"]}
    assert rows["2025-01-03"]["change"] == pytest.approx(0.10)
    assert rows["2025-01-06"]["change"] == pytest.approx(0.10)
    assert rows["2025-01-07"]["change"] == pytest.approx(0.0)


def test_after_close_reaction_shifts_to_next_day():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-01-03", "timing": "before_open"},
        {"id": "e2", "date": "2025-01-06", "timing": "after_close"},
    ])
    rows = {row["reaction_date"]: row for row in result.details["reactions"]}
    assert "2025-01-07" in rows


def test_event_on_non_trading_day_moves_to_next_bar():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-01-03", "timing": "before_open"},
        {"id": "e2", "date": "2025-01-04", "timing": "before_open"},
    ])
    rows = {row["reaction_date"]: row for row in result.details["reactions"]}
    assert rows["2025-01-06"]["change"] == pytest.approx(0.10)


def test_same_reaction_day_is_merged():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-01-03", "timing": "before_open"},
        {"id": "e2", "date": "2025-01-03", "timing": "during"},
        {"id": "e3", "date": "2025-01-08", "timing": "before_open"},
    ])
    assert result.details["merged"] == 1
    first = result.details["reactions"][0]
    assert first["ids"] == ["e1", "e2"]


def test_mean_abs_excludes_latest():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-01-03", "timing": "before_open"},
        {"id": "e2", "date": "2025-01-06", "timing": "before_open"},
        {"id": "e3", "date": "2025-01-07", "timing": "before_open"},
    ])
    assert result.value == pytest.approx(0.10)
    assert result.details["latest_abs_over_mean"] == pytest.approx(0.0)


def test_single_event_cannot_form_average():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-01-03", "timing": "before_open"},
    ])
    assert result.status == STATUS_NOT_MEANINGFUL


def test_no_reaction_yet_is_not_meaningful_but_lists_pending():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-02-01", "timing": "before_open"},
    ])
    assert result.status == STATUS_NOT_MEANINGFUL
    assert result.details["pending"] == ["e1"]


def test_unsorted_klines_are_rejected():
    result = earnings_reaction(list(reversed(_BARS)), [
        {"id": "e1", "date": "2025-01-03", "timing": "before_open"},
    ])
    assert result.status == STATUS_ERROR


def test_unknown_timing_is_rejected():
    result = earnings_reaction(_BARS, [
        {"id": "e1", "date": "2025-01-03", "timing": "intraday"},
    ])
    assert result.status == STATUS_ERROR


def test_surprise_basic():
    result = earnings_surprise(1.1, 1.0)
    assert result.value == pytest.approx(0.10)
    assert result.details["position"] == "above"


def test_surprise_negative():
    result = earnings_surprise(0.9, 1.0)
    assert result.value == pytest.approx(-0.10)


def test_surprise_midpoint_is_flagged():
    result = earnings_surprise(1.0, low=0.8, high=1.2)
    assert result.value == pytest.approx(0.0)
    assert result.details["estimate_is_midpoint"] is True


def test_surprise_without_estimate_or_range_is_error():
    result = earnings_surprise(1.0)
    assert result.status == STATUS_ERROR


def test_surprise_zero_estimate_is_not_meaningful():
    result = earnings_surprise(1.0, 0.0)
    assert result.status == STATUS_NOT_MEANINGFUL


def test_surprise_position_above_range():
    result = earnings_surprise(1.3, 1.0, low=0.9, high=1.2)
    assert result.details["position"] == "above"
    assert result.details["position_label"] == "高于预期区间"
