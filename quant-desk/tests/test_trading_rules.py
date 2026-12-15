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
    """ST 只能靠简称判：代码里看不出 ST，symbol 是 ``SH600000`` 这种形态。"""
    rules = TradingRules()
    bar = {"prev_close": 10.0}
    assert not rules.can_buy("SH600000", 10.6, 100, bar=bar, name="*ST浦发").ok
    assert rules.can_buy("SH600000", 10.4, 100, bar=bar, name="*ST浦发").ok


def test_st_without_name_falls_back_to_board():
    """没简称就按主板 10%，绝不猜 ST——猜错会把合法委托拒掉。"""
    rules = TradingRules()
    bar = {"prev_close": 10.0}
    assert rules.can_buy("SH600000", 10.6, 100, bar=bar).ok


def test_growth_board_has_20pct():
    """创业板/科创板 20%：涨 15% 是合法委托，以前被 10% 误判越界。"""
    rules = TradingRules()
    bar = {"prev_close": 10.0}
    assert rules.can_buy("SZ300750", 11.5, 100, bar=bar).ok
    assert not rules.can_buy("SZ300750", 12.0, 100, bar=bar).ok
    assert rules.can_buy("SH688981", 11.5, 100, bar=bar).ok


def test_bse_board_has_30pct():
    rules = TradingRules()
    bar = {"prev_close": 10.0}
    assert rules.can_buy("BJ830799", 12.9, 100, bar=bar).ok
    assert not rules.can_buy("BJ830799", 13.0, 100, bar=bar).ok


def test_pre_close_key_is_understood():
    """行情契约里叫 ``pre_close``，本地算的叫 ``prev_close``，两个都认。"""
    rules = TradingRules()
    bar = {"pre_close": 10.0}
    assert not rules.can_buy("SH600000", 11.0, 100, bar=bar).ok
    assert not rules.can_sell("SH600000", 9.0, 100, bar=bar,
                              position={"available_qty": 100}).ok


def test_disabled_rules_skip_check():
    rules = TradingRules(enable_qty_round=False)
    assert rules.can_buy("600000", 8.5, 150).ok
