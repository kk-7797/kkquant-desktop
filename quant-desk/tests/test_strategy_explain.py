"""W5-4 测试：回测解释。DoD —— 解释里每个数字都能在报告里找到同值。"""
from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio

from quant_desk.strategy import (
    BacktestExplanation,
    ExplainPoint,
    StrategyCreate,
    StrategyService,
    StrategyStore,
    build_envelope,
    build_explanation,
    verify_numbers,
)
from quant_desk.strategy.models import Strategy, StrategyBacktest

REPORT = {
    "strategy": "RSI 草稿",
    "initial_cash": 1000000.0,
    "final_value": 1002450.5,
    "pnl": 2450.5,
    "return_pct": 0.2451,
    "max_drawdown_pct": 18.6754,
    "trades": {"total": 27, "won": 14, "lost": 13, "win_rate": 51.85},
    "bars": 250,
    "annualized_return": 0.2473,
    "sharpe_ratio": 0.5123,
    "calmar_ratio": 0.0131,
    "profit_loss_ratio": 1.8471,
    "max_consecutive_losses": 4,
}

ASSUMPTIONS = {
    "market": "A股",
    "symbol": "600000",
    "timeframe": "日线",
    "sample": "最近 250 个交易日",
    "capital": "100 万元",
    "fee": "万三（0.03%）",
}


def strategy(params: dict | None = None) -> Strategy:
    return Strategy(
        id="strat-explain", name="RSI 草稿", code="x = 1", version=1,
        params=params if params is not None else {
            "template": "rsi_reversal", "period": 14, "oversold": 25,
            "overbought": 70, "ratio": 0.95, "assumptions": dict(ASSUMPTIONS)},
        created_at="2026-11-10T10:00:00", updated_at="2026-11-10T10:00:00")


def backtest(result: dict | None = None, count: int = 250) -> StrategyBacktest:
    return StrategyBacktest(
        id="bt-1", strategy_id="strat-explain", market="USHA", code="600000",
        count=count, result=REPORT if result is None else result,
        created_at="2026-11-10T10:00:05")


def test_every_number_in_explanation_exists_in_report():
    """DoD 本体：正常报告下，解释里一个对不上的数字都不能有。"""
    exp = build_explanation(strategy(), backtest())
    assert exp.has_report
    assert exp.verification.total > 20
    assert exp.verification.passed, exp.verification.unverified


def test_metrics_quote_report_values_not_derived_ones():
    exp = build_explanation(strategy(), backtest())
    by_key = {p.key: p for p in exp.metrics}
    assert "0.25%" in by_key["return_pct"].text
    assert "18.68%" in by_key["max_drawdown_pct"].text
    assert "27 笔" in by_key["trades"].text
    env = build_envelope(strategy(), backtest())
    for point in exp.metrics:
        assert point.refs, point.key
        for ref in point.refs:
            assert _dig(env, ref) is not None, ref


def _dig(obj, path):
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


def test_zero_trades_is_stated_as_no_sample_not_zero_win_rate():
    report = {**REPORT, "trades": {"total": 0, "won": 0, "lost": 0, "win_rate": 0.0}}
    exp = build_explanation(strategy(), backtest(report, count=250))
    text = " ".join(p.text for p in exp.metrics)
    assert "成交 0 笔" in text
    assert "没有成交支撑" in text
    assert exp.verification.passed, exp.verification.unverified
    verdicts = {c.key: c.verdict for c in exp.overfitting}
    assert verdicts["few_trades"] == "unknown"


def test_extended_metrics_placeholder_zeros_are_not_read_as_performance():
    """净值曲线不足两点时，引擎这几项返回 null，解释不能把它当「夏普 0」讲。"""
    exp = build_explanation(strategy(), backtest())
    text = " ".join(p.text for p in exp.metrics)
    assert "夏普比率 0" not in text
    assert "返回 null" in text
    assert exp.verification.passed, exp.verification.unverified


def test_extended_metrics_are_quoted_when_equity_exists():
    report = {**REPORT, "equity_curve": [{"value": 1000000.0}, {"value": 1002450.5}]}
    exp = build_explanation(strategy(), backtest(report))
    keys = {p.key for p in exp.metrics}
    assert {"annualized_return", "sharpe_ratio", "profit_loss_ratio"} <= keys
    assert exp.verification.passed, exp.verification.unverified


def test_trades_text_does_not_imply_won_plus_lost_equals_total():
    report = {**REPORT, "trades": {"total": 27, "won": 14, "lost": 12, "win_rate": 51.85}}
    exp = build_explanation(strategy(), backtest(report))
    trades = [p for p in exp.metrics if p.key == "trades"][0]
    # total=27 / won=14 / lost=12 → 差额 1 笔按平局计，必须说明，不能让人以为 14+12=27
    assert "差额按平局计" in trades.text
    assert exp.verification.passed, exp.verification.unverified


def test_sample_range_uses_run_record_and_assumptions():
    exp = build_explanation(strategy(), backtest())
    keys = {p.key for p in exp.sample}
    assert "bars" in keys and "assumption.symbol" in keys and "created_at" in keys
    text = " ".join(p.text for p in exp.sample)
    assert "USHA" in text and "600000" in text and "250 根" in text
    assert exp.verification.passed, exp.verification.unverified


def test_overfitting_warns_on_thin_sample():
    report = {**REPORT, "bars": 60, "trades": {"total": 5, "won": 3, "lost": 2, "win_rate": 60.0}}
    exp = build_explanation(strategy(), backtest(report, count=60))
    verdicts = {c.key: c.verdict for c in exp.overfitting}
    assert verdicts["few_trades"] == "warn"
    assert verdicts["sample_length"] == "warn"
    assert verdicts["out_of_sample"] == "unknown", "没做样本外就必须说不能判断"
    assert exp.verification.passed, exp.verification.unverified


def test_overfitting_flags_param_on_template_boundary():
    params = {"template": "rsi_reversal", "period": 14, "oversold": 1,
              "overbought": 70, "ratio": 0.95, "assumptions": dict(ASSUMPTIONS)}
    exp = build_explanation(strategy(params), backtest())
    edge = [c for c in exp.overfitting if c.key == "param_edge"][0]
    assert edge.verdict == "warn"
    assert "超卖线=1" in edge.detail and "下界 1" in edge.detail
    assert exp.verification.passed, exp.verification.unverified


def test_overfitting_flags_high_drawdown():
    report = {**REPORT, "max_drawdown_pct": 41.2345}
    exp = build_explanation(strategy(), backtest(report))
    dd = [c for c in exp.overfitting if c.key == "drawdown"][0]
    assert dd.verdict == "warn"
    assert exp.verification.passed, exp.verification.unverified


def test_failure_conditions_use_report_coordinates():
    exp = build_explanation(strategy(), backtest())
    assert exp.failure_conditions
    text = " ".join(p.text for p in exp.failure_conditions)
    assert "27 笔" in text and "18.68%" in text and "51.85%" in text
    assert exp.verification.passed, exp.verification.unverified


def test_verifier_rejects_a_number_that_is_not_in_the_report():
    """校验必须真的会失败，否则 DoD 只是自我声明。"""
    exp = build_explanation(strategy(), backtest())
    exp.metrics.append(ExplainPoint(
        key="bogus", text="年化约 3.3 倍于回撤", refs=[]))
    result = verify_numbers(exp, build_envelope(strategy(), backtest()))
    assert result.passed is False
    assert "3.3" in result.unverified


def test_no_report_is_said_out_loud():
    exp = build_explanation(strategy(), backtest({"error": "行情源不可用"}))
    assert exp.has_report is False
    assert "行情源不可用" in exp.metrics[0].text
    assert exp.verification.passed, exp.verification.unverified


@pytest_asyncio.fixture
async def svc(tmp_path: Path) -> StrategyService:
    store = StrategyStore(tmp_path / "explain.db")
    yield StrategyService(store)
    store.close()


async def test_service_explains_latest_backtest(svc: StrategyService):
    s = await svc.create(StrategyCreate(
        name="RSI 草稿", code="x = 1", explanation="均值回归",
        params={"template": "rsi_reversal", "period": 14, "oversold": 25,
                "assumptions": dict(ASSUMPTIONS)}))
    await svc.save_backtest(s.id, "USHA", "600000", 250, REPORT)
    exp = await svc.explain_backtest(s.id)
    assert exp is not None and exp.verification.passed
    assert exp.strategy_id == s.id


async def test_service_returns_none_without_backtest(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="空", code="x = 1", params={}))
    assert await svc.explain_backtest(s.id) is None
    assert await svc.explain_backtest("nope") is None


async def test_service_honours_backtest_id(svc: StrategyService):
    s = await svc.create(StrategyCreate(name="RSI", code="x = 1", params={}))
    bt = await svc.save_backtest(s.id, "USHA", "600000", 250, REPORT)
    exp = await svc.explain_backtest(s.id, bt.id)
    assert exp is not None and exp.backtest_id == bt.id
    assert await svc.explain_backtest(s.id, "bt-missing") is None
