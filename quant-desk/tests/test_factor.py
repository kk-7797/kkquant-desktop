"""因子工具链（P2）：IC/IR、分层、滚动样本的确定性测试。

重点不是「因子好不好」，而是引擎的三条纪律：
- 失败显性：样本不足/参数非法返回 error，不返回 0 冒充结论；
- 无前视：因子在 bar[i] 只用当根及之前数据；
- 可复现：同一输入每次输出逐位一致（不排序、不随机）。
"""
from __future__ import annotations

import math
from typing import Any

import pytest

from quant_desk.factor import (
    FACTORS,
    factor_names,
    factor_report,
    future_returns,
    get_factor,
    ic_analysis,
    layered_backtest,
    rolling_oos,
    spearman,
)


def _bars(closes: list[float], *, volumes: list[int] | None = None) -> list[dict[str, Any]]:
    """用收盘价序列造最小 K 线（因子只用 close，OHLC 给同值占位）。"""
    out = []
    for i, c in enumerate(closes):
        out.append({
            "date": f"2025-01-{i + 1:02d}",
            "open": c, "high": c, "low": c, "close": c,
            "volume": (volumes or [1_000_000] * len(closes))[i],
        })
    return out


def _trending_bars(n: int = 120) -> list[dict[str, Any]]:
    """涨幅递增的凸序列：动量与未来收益都单调递增，秩相关应强正（验 IC 方向用）。

    不用等比数列——等比数列里 momentum 与未来收益都是常数，Spearman 会因浮点噪声
    随机出符号；那恰好是引擎应报「常数退化」的场景，另设一条测试覆盖。
    """
    return _bars([100.0 + 0.5 * i * i for i in range(n)])


# --- 因子定义 -------------------------------------------------------------

def test_factor_names_are_stable():
    names = factor_names()
    assert "momentum" in names and "reversal" in names
    assert get_factor("no_such_factor") is None
    assert all(name in FACTORS for name in names)


def test_factor_alignment_and_no_forward_look():
    """momentum 前 window 根必须是 None；且 bar[i] 的值不随后续 bar 变化。"""
    closes = [100.0 + i for i in range(40)]
    bars = _bars(closes)
    values = get_factor("momentum").compute(bars, {"window": 5})
    assert len(values) == len(bars)
    assert values[:5] == [None] * 5
    assert values[5] is not None

    # 第 6 根起的值：只由 close[:6] 决定；改掉第 20 根不影响它
    truncated = _bars(closes[:6])
    v_trunc = get_factor("momentum").compute(truncated, {"window": 5})
    assert values[5] == v_trunc[5]


def test_factor_invalid_params_return_reason_not_exception():
    bars = _bars([100.0 + i for i in range(40)])
    spec = get_factor("momentum")
    assert spec.validate(bars, {"window": 0}) is not None
    assert spec.validate(bars, {"window": -3}) is not None
    assert spec.validate(_bars([1.0, 2.0]), {}) is not None  # 样本不足


# --- 未来收益与 Spearman --------------------------------------------------

def test_future_returns_alignment():
    bars = _bars([100, 110, 121, 133.1])
    fwd = future_returns(bars, 1)
    assert fwd[0] == pytest.approx(0.1)
    assert fwd[1] == pytest.approx(0.1)
    assert fwd[-1] is None  # 尾部不足 h 根
    with pytest.raises(ValueError):
        future_returns(bars, 0)


def test_spearman_perfect_and_degenerate():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)
    assert spearman([1, 1, 1, 1], [1, 2, 3, 4]) is None  # 常数退化
    assert spearman([1, 2], [1, 2]) is None  # 样本不足


# --- IC -------------------------------------------------------------------

def test_ic_positive_on_trending_market():
    result = ic_analysis(_trending_bars(), "momentum", horizon=5)
    assert "error" not in result
    assert result["ic"] > 0.8, f"强趋势下动量 IC 应显著为正，实际 {result['ic']}"
    assert result["samples"] > 0


def test_ic_insufficient_samples_return_error():
    result = ic_analysis(_bars([100.0, 101.0, 102.0]), "momentum", horizon=5)
    assert "error" in result
    assert "样本不足" in result["error"]
    assert "ic" not in result  # 绝不给一个伪装成结论的 0


def test_ic_invalid_horizon():
    assert "error" in ic_analysis(_trending_bars(), "momentum", horizon=0)


def test_ic_near_constant_is_reported_not_random_sign():
    """等比数列里动量/收益都是常数：必须报退化，不能拿浮点噪声出个正负号。"""
    bars = _bars([100.0 * (1.01 ** i) for i in range(120)])
    result = ic_analysis(bars, "momentum", horizon=5)
    assert "error" in result and "退化" in result["error"]
    assert "ic" not in result


# --- 分层回测 -------------------------------------------------------------

def test_layered_monotone_on_trend():
    result = layered_backtest(_trending_bars(), "momentum", horizon=5, layers=5)
    assert "error" not in result
    assert len(result["rows"]) == 5
    assert result["monotone_increasing"] is True
    assert result["spread"] > 0


def test_layered_insufficient_samples():
    result = layered_backtest(_bars([100.0 + i for i in range(20)]), "momentum",
                              horizon=5, layers=5)
    assert "error" in result


# --- 滚动样本外 -----------------------------------------------------------

def test_rolling_oos_returns_ic_series_and_ir():
    result = rolling_oos(_trending_bars(160), "momentum", horizon=5, window=40, step=20)
    assert "error" not in result
    assert len(result["windows"]) >= 2
    assert len(result["ic_series"]) >= 2
    assert all(not math.isnan(v) for v in result["ic_series"])
    assert result["positive_ratio"] > 0.5  # 涨幅递增的凸序列，多数窗口 IC 为正
    assert result["ir"] is not None and result["ir"] > 0


def test_rolling_oos_insufficient_windows():
    result = rolling_oos(_bars([100.0 + i for i in range(30)]), "momentum",
                         window=60, step=20)
    assert "error" in result


# --- 一页式报告 -----------------------------------------------------------

def test_factor_report_is_deterministic():
    bars = _trending_bars(120)
    a = factor_report(bars, "momentum", horizon=5)
    b = factor_report(bars, "momentum", horizon=5)
    assert a == b  # 逐位一致，无排序无随机


def test_factor_report_partial_failure_is_visible():
    """短样本里 OOS 窗口不够带 error，但 IC/分层能出就照常返回，不整份清空。"""
    bars = _trending_bars(60)
    report = factor_report(bars, "momentum", horizon=5)
    assert "error" not in report["ic"]
    assert "error" in report["oos"] or len(report["oos"].get("ic_series", [])) >= 2
