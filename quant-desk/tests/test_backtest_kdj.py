"""KDJ 内置回测与参数扫描：J 买入/卖出线要能被回测和调优。"""
from __future__ import annotations

from quant_desk.backtest import STRATEGIES, run_backtest, run_param_sweep
from quant_desk.backtest.offline_sample import sample_klines


def test_kdj_is_a_builtin_backtest_strategy():
    assert "kdj_reversal" in STRATEGIES


def test_kdj_backtest_runs_and_keeps_fill_records():
    bars = sample_klines("510300", 250)
    result = run_backtest(bars, strategy="kdj_reversal", j_buy=5, j_sell=80)
    assert result["bars"] == 250
    assert result["trades"]["total"] >= 0
    assert isinstance(result.get("fills"), list)


def test_backtest_result_carries_market_price_curve():
    bars = sample_klines("510300", 60)
    result = run_backtest(bars, strategy="buy_and_hold")
    curve = result["price_curve"]
    assert len(curve) == result["bars"]
    assert curve[0]["date"] == str(bars[0]["date"])[:10]
    assert curve[0]["close"] == round(float(bars[0]["close"]), 4)
    assert curve[-1]["close"] == round(float(bars[-1]["close"]), 4)


def test_kdj_sweep_covers_j_thresholds():
    bars = sample_klines("510300", 250)
    sweep = run_param_sweep(bars, strategy="kdj_reversal")
    cells = sweep["cells"]
    assert cells
    assert {tuple(sorted(cell["params"])) for cell in cells} == {("j_buy", "j_sell")}
    # 16 格：4 档 j_buy × 4 档 j_sell，整张网格都留在结果里，且不按收益排序
    assert sweep["summary"]["cells"] == 16
    assert sweep["summary"]["ok"] == 16
    assert sweep["summary"]["cells"] == len(cells)
