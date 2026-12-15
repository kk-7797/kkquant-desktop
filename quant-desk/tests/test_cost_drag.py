"""佣金吃掉多少：同一套信号把佣金归零重跑。

这个对照的量词是「佣金」而不是「成本」：账上真扣的只有佣金，印花税与滑点在
cost_stats 里只是估算、不进净值。把估算项也并进来，会把拖累说大。
"""
from __future__ import annotations

import pytest

from quant_desk.backtest import COST_DRAG_NOTE, compare_cost_drag
from quant_desk.backtest.cost_compare import compare_cost_drag as compare_direct
from quant_desk.backtest.offline_sample import sample_klines


def _bars() -> list[dict]:
    return sample_klines("600519", 250)


def test_drag_is_measured_by_rerunning_without_commission():
    result = compare_cost_drag(_bars(), strategy="sma_cross", commission=0.001)
    assert result["actual"]["fee"] and result["actual"]["fee"] > 0
    assert result["cost_free"]["fee"] == 0.0
    # 佣金归零后收益不该更低：差值为正表示佣金吃掉的部分
    assert result["commission_drag"]["return_pct"] >= 0
    assert result["actual"]["return_pct"] <= result["cost_free"]["return_pct"]
    assert result["note"] == COST_DRAG_NOTE


def test_estimated_costs_are_reported_separately_not_folded_in():
    """印花税与滑点是估算、没进净值：单独列，不并进「吃掉多少」。"""
    result = compare_cost_drag(_bars(), strategy="sma_cross", commission=0.001)
    estimated = result["estimated_only"]
    assert estimated["stamp_tax"] >= 0
    assert estimated["slippage"] >= 0
    assert estimated["total"] == pytest.approx(estimated["stamp_tax"] + estimated["slippage"])
    assert estimated["pct_of_cash"] is not None
    # 差额只由佣金解释：成本构成的估算项不出现在 commission_drag 里
    assert set(result["commission_drag"]) == {"return_pct", "amount"}


def test_commission_zero_means_no_drag():
    result = compare_cost_drag(_bars(), strategy="buy_and_hold", commission=0.0)
    assert result["commission_drag"]["return_pct"] == pytest.approx(0.0, abs=1e-9)


def test_trade_count_difference_is_reported():
    """整手取整会让两次成交笔数略有不同，必须能看出来。"""
    result = compare_cost_drag(_bars(), strategy="sma_cross", commission=0.001)
    assert isinstance(result["trades_differ"], bool)
    assert result["trades_differ"] == (
        result["actual"]["trades"] != result["cost_free"]["trades"])


def test_still_charged_fees_disqualify_the_comparison(monkeypatch):
    """去佣金那次仍扣费（说明还有 broker 侧费用没归零）时，宁可不给对照。"""
    from quant_desk.backtest import cost_compare

    class FakeResult(dict):
        pass

    calls = {"n": 0}

    def fake_run(*args, **kwargs):
        calls["n"] += 1
        fee = 12.0 if calls["n"] == 1 else 3.0   # 第二次仍扣了 3 元
        return FakeResult({
            "return_pct": 5.0 if calls["n"] == 1 else 5.2,
            "final_value": 1_050_000.0 if calls["n"] == 1 else 1_052_000.0,
            "trades": {"total": 4},
            "cost_stats": {"initial_cash": 1_000_000.0, "fee": fee,
                           "stamp_tax": 0.0, "slippage": 0.0},
        })

    monkeypatch.setattr(cost_compare, "run_backtest", fake_run)
    result = compare_direct(_bars(), strategy="sma_cross", commission=0.0003)
    assert "error" in result
    assert "对照不成立" in result["error"]


def test_missing_return_is_refused_instead_of_guessed(monkeypatch):
    from quant_desk.backtest import cost_compare

    def fake_run(klines, **kwargs):
        return {"return_pct": None, "final_value": 1_000_000.0,
                "trades": {"total": 0},
                "cost_stats": {"initial_cash": 1_000_000.0, "fee": 0.0}}

    monkeypatch.setattr(cost_compare, "run_backtest", fake_run)
    result = compare_direct(_bars(), strategy="sma_cross")
    assert "error" in result
    assert "收益率" in result["error"]


def test_note_says_which_cost_is_real():
    assert "佣金" in COST_DRAG_NOTE
    assert "估算" in COST_DRAG_NOTE
    assert "零成本" in COST_DRAG_NOTE
