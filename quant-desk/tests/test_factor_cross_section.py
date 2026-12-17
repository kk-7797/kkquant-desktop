"""多标的横截面因子测试（P3 深化）。

构造可验证的截面关系：涨幅越快的标的，未来 h 根收益也越高（凸性差异），
则 momentum 的横截面 IC 应为正；同时覆盖样本不足、日期不齐、无效参数、无前视边界。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quant_desk.factor import (  # noqa: E402
    cross_sectional_ic, cross_sectional_layered, cross_section_report,
)


def _bars(slope: float, n: int = 90, *, skip_date: str | None = None) -> list[dict[str, Any]]:
    """确定性价格序列：close = 100 + slope*i + 0.3*i^2（凸项让高动量标的未来收益也高）。

    ``skip_date`` 用于制造日期缺口，验证截面严格对齐。
    """
    out: list[dict[str, Any]] = []
    for i in range(n):
        date = f"2025-01-{i + 1:02d}" if i < 31 else f"2025-02-{i - 30:02d}"
        if date == skip_date:
            continue
        price = 100.0 + slope * i + 0.3 * i * i
        out.append({"date": date, "open": price, "high": price,
                    "low": price, "close": price, "volume": 1_000_000})
    return out


def _universe(n: int = 8) -> dict[str, list[dict[str, Any]]]:
    """n 只标的，斜率递增 → 截面动量排序稳定。"""
    return {f"S{i:03d}": _bars(slope=0.5 * i) for i in range(1, n + 1)}


def test_cross_sectional_ic_positive_when_momentum_predicts_cross_section():
    """高动量标的未来收益也高 → 横截面 IC 为正，且逐日序列齐全。"""
    result = cross_sectional_ic(_universe(), "momentum", horizon=3)
    assert "error" not in result, result
    assert result["ic_mean"] > 0, f"预期正 IC，实际 {result['ic_mean']}"
    assert result["days"] >= 3
    assert len(result["series"]) >= result["days"]
    assert all("ic" in p or "error" in p for p in result["series"])


def test_cross_sectional_ic_returns_error_when_too_few_codes():
    """标的数 < 5 → 返回 error，不拿 2-3 只的排名冒充截面结论。"""
    few = {f"S{i}": _bars(0.5 * i) for i in range(1, 4)}
    result = cross_sectional_ic(few, "momentum", horizon=3)
    assert "error" in result
    assert "有效截面日不足" in result["error"]


def test_cross_sectional_ic_empty_universe():
    assert "error" in cross_sectional_ic({}, "momentum")


def test_cross_sectional_ic_all_insufficient_bars():
    """所有标的样本都不足 → 显性报错，不静默返回空序列。"""
    tiny = {f"S{i}": _bars(0.5 * i, n=4) for i in range(1, 9)}
    result = cross_sectional_ic(tiny, "momentum", horizon=3)
    assert "error" in result
    assert "样本都不足" in result["error"]


def test_cross_section_date_alignment_skips_missing_day():
    """某标的缺一天 → 该日不进入截面（严格交集），其余日照常。"""
    uni = _universe(8)
    uni["S001"] = _bars(0.5, skip_date="2025-01-10")
    result = cross_sectional_ic(uni, "momentum", horizon=3)
    assert "error" not in result, result
    dates = [p["date"] for p in result["series"]]
    assert "2025-01-10" not in dates, "缺标的的截面日应被跳过"


def test_cross_sectional_layered_monotone():
    """分层：高因子层未来收益 ≥ 低因子层（本构造下应单调），spread 为正。"""
    result = cross_sectional_layered(_universe(15), "momentum", horizon=3, layers=5)
    assert "error" not in result, result
    assert result["monotone_increasing"] is True, result["rows"]
    assert result["spread"] > 0
    assert len(result["rows"]) == 5


def test_cross_sectional_layered_bad_layers():
    result = cross_sectional_layered(_universe(), "momentum", layers=1)
    assert "error" in result


def test_cross_sectional_ic_bad_horizon():
    result = cross_sectional_ic(_universe(), "momentum", horizon=0)
    assert "error" in result


def test_cross_sectional_report_partial_failure_visible():
    """截面样本够出 IC、但分层日不足时，分层带 error、IC 照常返回。"""
    report = cross_section_report(_universe(8), "momentum", horizon=5, layers=8)
    # 8 标的 × 5 层，每层 < 3 个 → 分层算不出，带 error；IC 应照常
    assert "error" not in report["ic"]
    assert "error" in report["layered"]
