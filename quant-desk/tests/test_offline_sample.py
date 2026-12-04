"""W5-5 测试：断网回测（随包样例行情）+ 游客态口径。

三条要守的东西：
1. 样例行情是**确定性**的——同一标的每次一样，不同标的不一样；
2. 样例行情能跑完回测（三个本地技能在断网时可跑）；
3. 样例数据必须一路标明来源，不许被读成真实行情。
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from quant_desk.api.app import _backtest_klines, get_owner_context
from quant_desk.backtest import (
    MARKET_SOURCE_OFFLINE,
    is_sample_source,
    run_backtest_with_factory,
    sample_klines,
)
from quant_desk.clients import MarketUnavailable
from quant_desk.strategy import Strategy, StrategyBacktest, build_explanation
from quant_desk.strategy.loader import make_strategy_factory
from quant_desk.strategy.templates import generate_from_template


def test_sample_is_deterministic_and_per_symbol():
    a1 = sample_klines("USHA", "600000", 250)
    a2 = sample_klines("USHA", "600000", 250)
    b = sample_klines("USHA", "600519", 250)
    assert a1 == a2, "同一标的两次生成必须一致，否则测试与解释都会飘"
    assert a1 != b
    assert len(a1) == 250


def test_sample_bars_are_valid_ohlcv():
    rows = sample_klines("USZA", "000001", 120)
    dates = [r["date"] for r in rows]
    assert dates == sorted(dates), "日期必须升序"
    for r in rows:
        assert r["low"] <= min(r["open"], r["close"]) <= max(r["open"], r["close"]) <= r["high"]
        assert r["low"] > 0 and r["volume"] > 0
    assert len({d for d in dates}) == len(dates)


def test_sample_count_is_clamped():
    assert len(sample_klines("USHA", "600000", 1)) == 30
    assert len(sample_klines("USHA", "600000", 9999)) == 500


def test_sample_runs_a_real_backtest():
    code, _ = generate_from_template("sma_cross", {"fast": 5, "slow": 20})
    report = run_backtest_with_factory(
        sample_klines("USHA", "600000", 300), make_strategy_factory(code),
        strategy_name="样例验证", cash=1_000_000.0, commission=0.0003)
    assert report["bars"] == 300
    assert "return_pct" in report and "trades" in report


def _strategy() -> Strategy:
    return Strategy(
        id="strat-offline", name="RSI 草稿", code="x = 1", version=1,
        params={"template": "rsi_reversal", "period": 14, "oversold": 25,
                "overbought": 70, "ratio": 0.95,
                "assumptions": {"market": "A股", "symbol": "600000"}},
        created_at="2026-11-10T10:00:00", updated_at="2026-11-10T10:00:00")


def _backtest(report: dict) -> StrategyBacktest:
    return StrategyBacktest(
        id="bt-offline", strategy_id="strat-offline", market="USHA", code="600000",
        count=300, result=report, created_at="2026-11-10T10:00:05")


def test_explanation_says_when_report_came_from_sample_data():
    code, _ = generate_from_template("sma_cross", {"fast": 5, "slow": 20})
    report = run_backtest_with_factory(
        sample_klines("USHA", "600000", 300),
        make_strategy_factory(code),
        strategy_name="样例验证", cash=1_000_000.0, commission=0.0003)
    report = {**report, "market_source": MARKET_SOURCE_OFFLINE}
    exp = build_explanation(_strategy(), _backtest(report))
    assert exp.market_source == MARKET_SOURCE_OFFLINE
    assert any("样例行情" in line for line in exp.limits), "用了样例数据就必须说出来"
    assert exp.verification.passed, exp.verification.unverified


class _FakeResolver:
    """替身 DataResolver：按预设返回解析结果，或抛行情不可用触发样例回退。"""

    def __init__(self, *, source: str | None = None,
                 rows: list[dict] | None = None,
                 error: Exception | None = None) -> None:
        self.source = source
        self.rows = rows or []
        self.error = error

    async def resolve_bars(self, market: str, code: str, *, count: int = 250,
                           mode: str = "backtest", adjust: str = "none", **kw):
        if self.error:
            raise self.error
        return SimpleNamespace(source=self.source, rows=self.rows)


def test_backtest_klines_falls_back_to_sample_when_market_down():
    app = FastAPI()
    app.state.data_resolver = _FakeResolver(
        error=MarketUnavailable("FQGate 与受控端均不可用：断网测试"))
    source, rows = asyncio.run(_backtest_klines(app, "USHA", "600000", 250))
    assert is_sample_source(source)
    assert len(rows) == 250


def test_backtest_klines_keeps_live_source_when_available():
    rows = sample_klines("USHA", "600000", 30)
    app = FastAPI()
    app.state.data_resolver = _FakeResolver(source="fqgate", rows=rows)
    source, got = asyncio.run(_backtest_klines(app, "USHA", "600000", 10))
    assert source == "fqgate"
    assert got == rows


class _Req:
    def __init__(self, headers: dict[str, str] | None = None):
        self.headers = headers or {}


def test_guest_is_the_safe_default_without_login():
    assert get_owner_context(_Req()).owner_scope == "GUEST"
    assert get_owner_context(_Req({"X-KK-Local-Token": "tok"})).owner_scope == "GUEST"
    assert get_owner_context(_Req({"X-Owner-Scope": "PERSON",
                                   "X-Owner-Id": "u-1"})).owner_scope == "PERSON"


def test_sample_source_helper_is_exact():
    assert is_sample_source("offline_sample")
    assert not is_sample_source("fqgate")
    assert not is_sample_source(None)


@pytest.mark.parametrize("template", ["sma_cross", "rsi_reversal", "macd_cross", "kdj_reversal"])
def test_sample_data_can_exercise_each_template(template: str):
    """断网可跑"这几个技能要能真的跑出报告，不能只是不报错。"""
    params = {"sma_cross": {"fast": 5, "slow": 20},
              "rsi_reversal": {"period": 14, "oversold": 25, "overbought": 70, "ratio": 0.95},
              "macd_cross": {"fast": 12, "slow": 26, "signal": 9},
              "kdj_reversal": {"period": 9, "j_buy": 5, "j_sell": 80,
                               "ratio": 0.95}}[template]
    code, _ = generate_from_template(template, params)
    report = run_backtest_with_factory(
        sample_klines("USHA", "600000", 250), make_strategy_factory(code),
        strategy_name=template, cash=1_000_000.0, commission=0.0003)
    assert report["bars"] == 250
    assert report["trades"]["total"] >= 0
