"""累计值 → 单季 → TTM 的手算样例。"""
from __future__ import annotations

import pytest

from quant_desk.calc import (
    STATUS_ERROR,
    STATUS_NOT_MEANINGFUL,
    STATUS_OK,
    latest_quarter,
    qoq,
    quarterize,
    ttm_from_ytd,
    ttm_sum,
    ttm_yoy,
    ttm_yoy_from_ytd,
)


def _cum(*rows: tuple[str, float | None]) -> list[dict[str, object]]:
    return [{"period": period, "value": value} for period, value in rows]


def test_quarterize_subtracts_previous_cumulative():
    result = quarterize(_cum(("2025-03-31", 100.0), ("2025-06-30", 260.0),
                             ("2025-09-30", 450.0)), "元")
    assert result.status == STATUS_OK
    assert result.value == 3
    assert [row["value"] for row in result.details["series"]] == [100.0, 160.0, 190.0]


def test_quarterize_missing_previous_quarter_stays_null():
    result = quarterize(_cum(("2025-03-31", 100.0), ("2025-09-30", 450.0)), "元")
    assert result.value == 1
    rows = {row["period"]: row for row in result.details["series"]}
    assert rows["2025-09-30"]["value"] is None
    assert "Q2" in rows["2025-09-30"]["reason"]


def test_quarterize_requires_quarter_end():
    result = quarterize(_cum(("2025-04-30", 100.0)), "元")
    assert result.status == STATUS_ERROR
    assert "季末日" in result.reason


def test_quarterize_rejects_unknown_money_unit():
    result = quarterize(_cum(("2025-03-31", 100.0)), "%")
    assert result.status == STATUS_ERROR


def test_latest_quarter_skips_null_tail():
    result = latest_quarter(_cum(("2025-03-31", 100.0), ("2025-06-30", 160.0),
                                 ("2025-09-30", None)), "元")
    assert result.value == pytest.approx(160.0)
    assert result.details["period"] == "2025-06-30"


def test_ttm_sum_adds_four_quarters():
    single = _cum(("2025-03-31", 10.0), ("2025-06-30", 20.0),
                  ("2025-09-30", 30.0), ("2025-12-31", 40.0))
    result = ttm_sum(single, "2025-12-31", "元")
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(100.0)


def test_ttm_sum_refuses_three_quarters():
    single = _cum(("2025-03-31", 10.0), ("2025-06-30", 20.0),
                  ("2025-12-31", 40.0))
    result = ttm_sum(single, "2025-12-31", "元")
    assert result.status == STATUS_NOT_MEANINGFUL
    assert result.details["missing"] == ["2025-09-30"]


def test_ttm_yoy_needs_eight_quarters():
    single = _cum(("2024-03-31", 10.0), ("2024-06-30", 20.0),
                  ("2024-09-30", 30.0), ("2024-12-31", 40.0),
                  ("2025-03-31", 12.0), ("2025-06-30", 22.0),
                  ("2025-09-30", 33.0), ("2025-12-31", 44.0))
    result = ttm_yoy(single, "2025-12-31", "元")
    assert result.value == pytest.approx(0.11)


def test_ttm_yoy_base_nonpositive_is_not_meaningful():
    single = _cum(("2024-03-31", -10.0), ("2024-06-30", -20.0),
                  ("2024-09-30", -30.0), ("2024-12-31", -40.0),
                  ("2025-03-31", 12.0), ("2025-06-30", 22.0),
                  ("2025-09-30", 33.0), ("2025-12-31", 44.0))
    result = ttm_yoy(single, "2025-12-31", "元")
    assert result.status == STATUS_NOT_MEANINGFUL


def test_qoq_uses_previous_single_quarter():
    single = _cum(("2025-06-30", 100.0), ("2025-09-30", 110.0))
    result = qoq(single, "2025-09-30", "元")
    assert result.value == pytest.approx(0.10)


def _ytd(*rows: tuple[str, float]) -> list[dict[str, object]]:
    return [{"period": period, "value": value} for period, value in rows]


def test_ttm_from_ytd_bridges_three_spans():
    # TTM = 55（2025H1）+ 100（2024 全年）− 40（2024H1）
    cumulative = _ytd(("2024-01-01..2024-06-30", 40.0),
                      ("2024-01-01..2024-12-31", 100.0),
                      ("2025-01-01..2025-06-30", 55.0))
    result = ttm_from_ytd(cumulative, "2025-01-01..2025-06-30", "元")
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(115.0)
    assert result.details["method"] == "ytd_bridge"


def test_ttm_from_ytd_full_year_is_itself():
    cumulative = _ytd(("2024-01-01..2024-12-31", 100.0))
    result = ttm_from_ytd(cumulative, "2024-01-01..2024-12-31", "元")
    assert result.value == pytest.approx(100.0)
    assert result.details["method"] == "full_year"


def test_ttm_from_ytd_missing_prior_year_is_not_meaningful():
    cumulative = _ytd(("2025-01-01..2025-06-30", 55.0))
    result = ttm_from_ytd(cumulative, "2025-01-01..2025-06-30", "元")
    assert result.status == STATUS_NOT_MEANINGFUL
    assert "上一完整年度" in result.reason


def test_ttm_yoy_from_ytd():
    # 2025H1 TTM = 55 + 100 − 40 = 115；2024H1 TTM = 40 + 80 − 30 = 90
    cumulative = _ytd(("2023-01-01..2023-06-30", 30.0),
                      ("2023-01-01..2023-12-31", 80.0),
                      ("2024-01-01..2024-06-30", 40.0),
                      ("2024-01-01..2024-12-31", 100.0),
                      ("2025-01-01..2025-06-30", 55.0))
    result = ttm_yoy_from_ytd(cumulative, "2025-01-01..2025-06-30", "元")
    assert result.status == STATUS_OK
    assert result.value == pytest.approx(115.0 / 90.0 - 1)
    assert result.details["ttm_base"] == pytest.approx(90.0)


def test_ttm_yoy_from_ytd_without_last_year_span():
    cumulative = _ytd(("2024-01-01..2024-12-31", 100.0),
                      ("2025-01-01..2025-06-30", 55.0))
    result = ttm_yoy_from_ytd(cumulative, "2025-01-01..2025-06-30", "元")
    assert result.status == STATUS_NOT_MEANINGFUL
