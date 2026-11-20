"""A 股交易规则引擎测试。"""
from __future__ import annotations

from quant_desk.trading_rules import TradingRules


def test_buy_qty_must_be_100_multiple():
    rules = TradingRules()
    assert not rules.can_buy("600000", 8.5, 150).ok
    assert rules.can_buy("600000", 8.5, 100).ok


def test_buy_suspended_rejected():
    rules = TradingRules()
    bar = {"suspended": True}
    assert not rules.can_buy("600000", 8.5, 100, bar=bar).ok


def test_buy_at_limit_price_rejected():
    rules = TradingRules()
    bar = {"prev_close": 10.0}
    assert not rules.can_buy("600000", 11.0, 100, bar=bar).ok


def test_sell_t_plus_1_rejected():
    rules = TradingRules()
    position = {"available_qty": 50}
    assert not rules.can_sell("600000", 7.0, 100, position=position).ok


def test_sell_at_limit_down_rejected():
    rules = TradingRules()
    bar = {"prev_close": 10.0}
    assert not rules.can_sell("600000", 9.0, 100, bar=bar).ok


def test_compute_cost_buy_no_stamp_duty():
    rules = TradingRules()
    cost = rules.compute_cost(10000, "buy")
    assert cost.stamp_duty == 0
    assert cost.commission > 0


def test_compute_cost_sell_has_stamp_duty():
    rules = TradingRules()
    cost = rules.compute_cost(10000, "sell")
    assert cost.stamp_duty == 10.0
    assert cost.commission > 0


def test_round_price():
    rules = TradingRules()
    assert rules.round_price(8.567) == 8.57


def test_st_price_limit_5pct():
    rules = TradingRules()
    bar = {"prev_close": 10.0}
    assert not rules.can_buy("ST600000", 10.6, 100, bar=bar).ok
    assert rules.can_buy("ST600000", 10.4, 100, bar=bar).ok


def test_disabled_rules_skip_check():
    rules = TradingRules(enable_qty_round=False)
    assert rules.can_buy("600000", 8.5, 150).ok
