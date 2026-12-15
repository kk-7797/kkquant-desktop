"""参数扫描的口径：跑完整张网格，但不排序、不标最优。

「参数稍微换一下，结论还在不在」和「哪组参数最好」是两件事。后者在同一段历史上
挑出最好的格子再拿它说事，正是过拟合本身，所以引擎这一层不给这个口径。
"""
from __future__ import annotations

import pytest

from quant_desk.backtest import STRATEGIES, run_param_sweep
from quant_desk.backtest.engine import DEFAULT_GRIDS, SWEEP_NOTE
from quant_desk.backtest.offline_sample import sample_klines

BARS = 250


def _bars() -> list[dict]:
    return sample_klines("600519", BARS)


def test_sweep_returns_whole_grid_in_grid_order():
    sweep = run_param_sweep(_bars(), strategy="sma_cross",
                            param_grid={"fast": [5, 10], "slow": [20, 30]})
    assert sweep["strategy"] == "sma_cross"
    assert sweep["grid"] == {"fast": [5, 10], "slow": [20, 30]}
    assert [cell["params"] for cell in sweep["cells"]] == [
        {"fast": 5, "slow": 20},
        {"fast": 5, "slow": 30},
        {"fast": 10, "slow": 20},
        {"fast": 10, "slow": 30},
    ]
    assert sweep["summary"]["cells"] == 4
    assert sweep["note"] == SWEEP_NOTE


def test_sweep_never_ranks_or_marks_a_best_cell():
    """结果里不能出现 best / rank / top 这类口径——排序是调用方的选择，引擎不给。"""
    sweep = run_param_sweep(_bars(), strategy="sma_cross")
    assert set(sweep) == {"strategy", "grid", "cells", "summary", "note"}
    for cell in sweep["cells"]:
        assert "rank" not in cell and "best" not in cell
    # 收益不是单调递减：整张网格原样返回，不按收益排过
    returns = [cell["return_pct"] for cell in sweep["cells"] if cell["status"] == "ok"]
    assert returns != sorted(returns, reverse=True) or len(set(returns)) == 1


def test_invalid_cells_are_kept_with_a_reason():
    """快线不短于慢线的格子本身不成立：标 invalid、给原因，但不从网格里删。"""
    sweep = run_param_sweep(_bars(), strategy="sma_cross",
                            param_grid={"fast": [20, 60], "slow": [20, 30]})
    cells = sweep["cells"]
    assert len(cells) == 4
    invalid = [cell for cell in cells if cell["status"] == "invalid"]
    assert {tuple(sorted(cell["params"].items())) for cell in invalid} == {
        (("fast", 20), ("slow", 20)),
        (("fast", 60), ("slow", 20)),
        (("fast", 60), ("slow", 30)),
    }
    assert all(cell["reason"] for cell in invalid)
    assert all("return_pct" not in cell for cell in invalid)
    assert sweep["summary"]["invalid"] == 3
    # invalid 是参数不成立，不是「没跑出来」：网格仍算完整
    assert sweep["summary"]["complete"] is True


def test_params_the_strategy_does_not_accept_are_invalid_not_silent():
    """sma_cross 没有 oversold 参数：这一格标 invalid 并给原因，而不是静默消失成空结果。"""
    sweep = run_param_sweep(_bars(), strategy="sma_cross",
                            param_grid={"oversold": [20, 30]})
    assert sweep["summary"]["cells"] == 2
    assert sweep["summary"]["ok"] == 0
    assert sweep["summary"]["invalid"] == 2
    assert "接受" in sweep["cells"][0]["reason"]


def test_summary_describes_distribution_not_a_winner():
    sweep = run_param_sweep(_bars(), strategy="sma_cross")
    summary = sweep["summary"]
    assert summary["cells"] == 9
    assert summary["ok"] + summary["invalid"] + summary["error"] == summary["cells"]
    assert 0.0 <= summary["positive_share"] <= 1.0
    assert summary["return_min"] <= summary["return_max"]
    assert summary["complete"] is True


def test_default_grid_follows_the_strategy_parameters():
    """每个内置策略的默认网格必须用它自己的参数名，否则整盘都会 invalid。"""
    for strategy in STRATEGIES:
        grid = DEFAULT_GRIDS.get(strategy)
        assert grid, f"{strategy} 缺默认网格"
    kdj = run_param_sweep(_bars(), strategy="kdj_reversal")
    assert kdj["summary"]["ok"] > 0
    rsi = run_param_sweep(_bars(), strategy="rsi_reversal")
    assert rsi["summary"]["ok"] > 0
    assert set(rsi["grid"]) == {"oversold", "overbought"}


def test_empty_or_malformed_grid_is_rejected():
    with pytest.raises(ValueError):
        run_param_sweep(_bars(), param_grid={})
    with pytest.raises(ValueError):
        run_param_sweep(_bars(), param_grid={"fast": []})
