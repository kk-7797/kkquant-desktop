"""策略级风控 + 模拟盘测试。"""
from __future__ import annotations

import pytest

from quant_desk.strategy_risk import StrategyRiskConfig, StrategyRiskGate
from quant_desk.paper_trading import PaperTradingAccount


# --- 策略级风控 -----------------------------------------------------------

def test_strategy_risk_passes_valid_signal():
    gate = StrategyRiskGate(StrategyRiskConfig())
    r = gate.check_signal("600000", 10000, 1_000_000)
    assert r.ok


def test_strategy_risk_daily_value_cap():
    gate = StrategyRiskGate(StrategyRiskConfig(max_daily_value=50000))
    gate.check_signal("600000", 40000, 1_000_000)
    gate.record_signal("600000", 40000)
    r = gate.check_signal("600000", 20000, 1_000_000)
    assert not r.ok
    assert "日内额度" in r.reason


def test_strategy_risk_signal_frequency_cap():
    gate = StrategyRiskGate(StrategyRiskConfig(max_signals_per_day=2))
    gate.record_signal("A", 1000)
    gate.record_signal("B", 1000)
    r = gate.check_signal("C", 1000, 1_000_000)
    assert not r.ok
    assert "信号上限" in r.reason


def test_strategy_risk_max_positions():
    gate = StrategyRiskGate(StrategyRiskConfig(max_positions=2))
    gate.record_signal("A", 1000)
    gate.record_signal("B", 1000)
    r = gate.check_signal("C", 1000, 1_000_000)
    assert not r.ok
    assert "持仓数" in r.reason


def test_strategy_risk_cooldown_after_stops():
    gate = StrategyRiskGate(StrategyRiskConfig(
        stop_loss_threshold=2, signal_cooldown_secs=3600))
    gate.record_stop_loss()
    gate.record_stop_loss()
    r = gate.check_signal("A", 1000, 1_000_000)
    assert not r.ok
    assert "冷却" in r.reason


def test_strategy_risk_position_pct_cap():
    gate = StrategyRiskGate(StrategyRiskConfig(max_position_pct=0.05))
    r = gate.check_signal("A", 60000, 1_000_000)
    assert not r.ok
    assert "占比" in r.reason


def test_strategy_risk_win_resets_stops():
    gate = StrategyRiskGate(StrategyRiskConfig(
        stop_loss_threshold=3, signal_cooldown_secs=3600))
    gate.record_stop_loss()
    gate.record_stop_loss()
    gate.record_win()
    gate.record_stop_loss()
    r = gate.check_signal("A", 1000, 1_000_000)
    assert r.ok


# --- 模拟盘 ---------------------------------------------------------------

def test_paper_buy_reduces_cash():
    acct = PaperTradingAccount(initial_cash=100000)
    r = acct.buy("600000", 100, 8.5)
    assert r["ok"]
    assert acct.cash < 100000


def test_paper_buy_insufficient_funds():
    acct = PaperTradingAccount(initial_cash=100)
    r = acct.buy("600000", 100, 8.5)
    assert not r["ok"]
    assert "资金不足" in r["reason"]


def test_paper_sell_t_plus_1_blocked():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.5)
    r = acct.sell("600000", 100, 9.0)
    assert not r["ok"]
    assert "T+1" in r["reason"]


def test_paper_settle_day_enables_selling():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.5)
    acct.settle_day()
    r = acct.sell("600000", 100, 9.0)
    assert r["ok"]


def test_paper_sell_increases_cash():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.0)
    acct.settle_day()
    cash_before = acct.cash
    acct.sell("600000", 100, 9.0)
    assert acct.cash > cash_before


def test_paper_can_go_live_blocked_by_days():
    acct = PaperTradingAccount()
    result = acct.can_go_live(min_days=20)
    assert not result["can_go_live"]
    assert any("20" in b for b in result["blockers"])


def test_paper_can_go_live_after_20_days():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.0)
    acct.settle_day()
    for _ in range(19):
        acct.settle_day()
    acct.sell("600000", 100, 9.0)
    result = acct.can_go_live(min_days=20)
    assert result["can_go_live"]


def test_paper_summary_shape():
    acct = PaperTradingAccount(initial_cash=500000)
    s = acct.summary()
    assert s["initial_cash"] == 500000
    assert "positions" in s and "trades" in s