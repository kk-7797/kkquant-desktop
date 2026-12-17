"""多因子横向对比（P3 深化）：纯函数行为。

覆盖：默认全部内置因子、去重保序、未知因子单行报错不拖垮其他行、
样本不足时每行显式 error 且指标为 None（不拿 0 顶替）、部分段落失败标 partial、
非字符串因子名、响应不含任何排序/推荐字段。
"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.factor import FACTORS, factor_compare


def _bars(n: int = 120) -> list[dict[str, Any]]:
    """确定性凸序列 + 可变成交量：动量/波动率与未来收益同向，反转反向。"""
    out: list[dict[str, Any]] = []
    for i in range(n):
        date = f"2025-{1 + i // 28:02d}-{i % 28 + 1:02d}"
        price = 100.0 + 1.0 * i + 0.3 * i * i + (i % 5) * 0.4
        out.append({
            "date": date, "open": price, "high": price, "low": price,
            "close": price,
            "volume": 1_000_000 + (i % 7) * 120_000 + i * 1000,
        })
    return out


_KW = dict(horizon=3, layers=4, oos_window=30, oos_step=15, params={"window": 10})
_ROW_KEYS = {
    "factor", "status", "ic", "ic_samples", "layered_monotone", "layer_spread",
    "oos_ic_mean", "oos_ir", "oos_positive_ratio", "errors",
}


def test_compare_defaults_to_all_builtin_factors_in_order():
    for factors in (None, []):
        res = factor_compare(_bars(), factors, **_KW)
        assert res["bars"] == 120
        assert res["horizon"] == 3 and res["layers"] == 4
        names = [row["factor"] for row in res["factors"]]
        assert names == list(FACTORS)
        for row in res["factors"]:
            assert set(row) == _ROW_KEYS
            assert row["status"] == "ok", row
            assert row["errors"] == {}
            assert isinstance(row["ic"], float)
            assert isinstance(row["oos_ic_mean"], float)
            assert isinstance(row["oos_ir"], float)
            assert row["layered_monotone"] in (True, False)
            assert isinstance(row["layer_spread"], float)
        by_name = {row["factor"]: row for row in res["factors"]}
        assert by_name["momentum"]["ic"] > 0.8
        assert by_name["reversal"]["ic"] < -0.8
        # 不排序、不标最优：只有说明文字，没有任何 rank / best 字段
        assert "不排序" in res["note"] and "不标最优" in res["note"]
        assert "rank" not in res and "best" not in res


def test_compare_deduplicates_input_and_keeps_order():
    full = {row["factor"]: row for row in factor_compare(_bars(), **_KW)["factors"]}
    res = factor_compare(_bars(), ["reversal", "momentum", "reversal"], **_KW)
    names = [row["factor"] for row in res["factors"]]
    assert names == ["reversal", "momentum"]
    by_name = {row["factor"]: row for row in res["factors"]}
    assert by_name["reversal"]["ic"] == full["reversal"]["ic"]
    assert by_name["momentum"]["ic"] == full["momentum"]["ic"]


def test_compare_accepts_single_factor_string():
    res = factor_compare(_bars(), "volatility", **_KW)
    assert [row["factor"] for row in res["factors"]] == ["volatility"]
    assert res["factors"][0]["status"] == "ok"


def test_unknown_factor_row_is_explicit_error_without_affecting_others():
    res = factor_compare(_bars(), ["no_such", "momentum"], **_KW)
    bad, good = res["factors"]
    assert bad["factor"] == "no_such"
    assert bad["status"] == "error"
    assert bad["ic"] is None and bad["oos_ir"] is None
    assert "未知因子" in bad["errors"]["factor"]
    assert good["factor"] == "momentum" and good["status"] == "ok"
    assert good["ic"] > 0.8


def test_short_history_is_explicit_error_not_zero():
    res = factor_compare(_bars(8), ["momentum"], horizon=3, layers=4)
    row = res["factors"][0]
    assert row["status"] == "error"
    for metric in ("ic", "ic_samples", "layered_monotone", "layer_spread",
                   "oos_ic_mean", "oos_ir", "oos_positive_ratio"):
        assert row[metric] is None, f"{metric} 不应拿 0 或假值顶替"
    assert set(row["errors"]) == {"ic", "layered", "oos"}
    assert all("样本不足" in msg for msg in row["errors"].values())


def test_partial_section_failure_marks_partial_and_keeps_other_metrics():
    # 50 根：IC/分层可算，但滚动窗口 60 根放不下 → 只有 oos 段失败
    res = factor_compare(_bars(50), ["momentum"], horizon=3, layers=2,
                         oos_window=60, oos_step=20, params={"window": 10})
    row = res["factors"][0]
    assert row["status"] == "partial"
    assert set(row["errors"]) == {"oos"}
    assert "有效 IC 窗口不足" in row["errors"]["oos"]
    assert isinstance(row["ic"], float)
    assert isinstance(row["layer_spread"], float)
    assert row["oos_ic_mean"] is None and row["oos_ir"] is None


def test_invalid_factor_params_visible_per_row():
    res = factor_compare(_bars(), ["momentum"], params={"window": 0})
    row = res["factors"][0]
    assert row["status"] == "error"
    assert row["ic"] is None
    assert all("window 必须是正整数" in msg for msg in row["errors"].values())


def test_empty_bars_and_non_string_factor_name():
    res = factor_compare([], ["momentum"], horizon=3)
    assert res["bars"] == 0
    assert res["factors"][0]["status"] == "error"
    assert res["factors"][0]["ic"] is None

    res2 = factor_compare(_bars(), [123], **_KW)  # type: ignore[list-item]
    row = res2["factors"][0]
    assert row["factor"] == "123"
    assert row["status"] == "error"
    assert "非空字符串" in row["errors"]["factor"]


@pytest.mark.parametrize("horizon", [0, -1, True])
def test_invalid_horizon_is_explicit(horizon: Any):
    res = factor_compare(_bars(), ["momentum"], horizon=horizon)
    row = res["factors"][0]
    assert row["status"] == "error"
    assert row["ic"] is None
    assert all("horizon" in msg for msg in row["errors"].values())
