"""监控规则引擎与巡检引擎测试。

规则评估错误 = 告警泛滥或漏报，直接影响留存（方案 4.1.3 防骚扰是关键）。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from quant_desk.advice import AdviceService, AdviceStore
from quant_desk.monitor import (
    MarketSnapshot,
    MonitorEngine,
    QuoteData,
    Rule,
    RuleEngine,
    is_trading_hours,
    is_weekday,
)

# --- 交易时段 -------------------------------------------------------------

def test_is_weekday():
    assert is_weekday(datetime(2026, 10, 23))  # 周五
    assert not is_weekday(datetime(2026, 10, 24))  # 周六


def test_trading_hours_morning_session():
    assert is_trading_hours(datetime(2026, 10, 23, 10, 30))
    assert not is_trading_hours(datetime(2026, 10, 23, 11, 35))


def test_trading_hours_afternoon_session():
    assert is_trading_hours(datetime(2026, 10, 23, 14, 0))
    assert not is_trading_hours(datetime(2026, 10, 23, 15, 1))


def test_trading_hours_weekend():
    assert not is_trading_hours(datetime(2026, 10, 24, 10, 30))  # 周六


def test_trading_hours_lunch_break():
    assert not is_trading_hours(datetime(2026, 10, 23, 12, 0))


# --- 规则评估 -------------------------------------------------------------

def _snap(**kw) -> MarketSnapshot:
    return MarketSnapshot(**kw)


def test_stop_loss_hit_triggers():
    rule = Rule(id="r1", type="stop_loss_hit", target="600000")
    snap = _snap(quotes={"600000": QuoteData("600000", 7.8)},
                 stop_losses={"600000": 8.0})
    triggers = RuleEngine()
    triggers.add(rule)
    result = triggers.evaluate(snap)
    assert len(result) == 1
    assert "止损" in result[0].message


def test_stop_loss_not_hit_no_trigger():
    rule = Rule(id="r1", type="stop_loss_hit", target="600000")
    snap = _snap(quotes={"600000": QuoteData("600000", 8.5)},
                 stop_losses={"600000": 8.0})
    engine = RuleEngine()
    engine.add(rule)
    assert engine.evaluate(snap) == []


def test_price_drop_pct_triggers():
    rule = Rule(id="r1", type="price_drop_pct", target="600000",
                params={"pct": 3.0})
    snap = _snap(quotes={"600000": QuoteData("600000", 9.5, prev_close=10.0)})
    engine = RuleEngine()
    engine.add(rule)
    result = engine.evaluate(snap)
    assert len(result) == 1


def test_price_breakout_triggers():
    rule = Rule(id="r1", type="price_breakout", target="600000",
                params={"level": 10.0})
    snap = _snap(quotes={"600000": QuoteData("600000", 10.5)})
    engine = RuleEngine()
    engine.add(rule)
    assert len(engine.evaluate(snap)) == 1


def test_position_concentration_triggers():
    rule = Rule(id="r1", type="position_concentration", target="600000",
                params={"pct": 30.0})
    snap = _snap(total_asset=100000,
                 position_values={"600000": 40000})
    engine = RuleEngine()
    engine.add(rule)
    assert len(engine.evaluate(snap)) == 1


def test_system_degraded_triggers_p0():
    rule = Rule(id="r1", type="system_degraded")
    snap = _snap(market_online=False)
    engine = RuleEngine()
    engine.add(rule)
    result = engine.evaluate(snap)
    assert len(result) == 1
    assert result[0].level == "P0"


def test_risk_cap_usage_triggers():
    rule = Rule(id="r1", type="risk_cap_usage", params={"pct": 80.0})
    snap = _snap(risk_used_pct=85.0)
    engine = RuleEngine()
    engine.add(rule)
    result = engine.evaluate(snap)
    assert len(result) == 1
    assert result[0].level == "P0"


def test_disabled_rule_skipped():
    rule = Rule(id="r1", type="system_degraded", enabled=False)
    snap = _snap(market_online=False)
    engine = RuleEngine()
    engine.add(rule)
    assert engine.evaluate(snap) == []


# --- 防骚扰 ---------------------------------------------------------------

def test_cooldown_prevents_repeat():
    rule = Rule(id="r1", type="system_degraded", cooldown_secs=3600)
    snap = _snap(market_online=False)
    engine = RuleEngine()
    engine.add(rule)
    assert len(engine.evaluate(snap)) == 1
    assert len(engine.evaluate(snap)) == 0  # 冷却期内


def test_daily_limit_caps_triggers():
    rule = Rule(id="r1", type="system_degraded",
                cooldown_secs=0, daily_limit=2)
    snap = _snap(market_online=False)
    engine = RuleEngine()
    engine.add(rule)
    assert len(engine.evaluate(snap)) == 1
    assert len(engine.evaluate(snap)) == 1
    # 达到上限后补一条合并汇总（W4-3），不再逐条推
    third = engine.evaluate(snap)
    assert len(third) == 1
    assert "已合并" in third[0].message
    assert engine.evaluate(snap) == []  # 汇总当天只发一次


def test_reset_daily_clears_count():
    rule = Rule(id="r1", type="system_degraded",
                cooldown_secs=0, daily_limit=1)
    snap = _snap(market_online=False)
    engine = RuleEngine()
    engine.add(rule)
    engine.evaluate(snap)
    digest = engine.evaluate(snap)
    assert "已合并" in digest[0].message
    engine.reset_daily()
    after = engine.evaluate(snap)
    assert len(after) == 1
    assert "已合并" not in after[0].message


# --- 巡检引擎 -------------------------------------------------------------

@pytest.fixture
async def advice_svc(tmp_path: Path) -> AdviceService:
    return AdviceService(AdviceStore(tmp_path / "mon.db"))


@pytest.mark.asyncio
async def test_engine_tick_persists_alert(advice_svc: AdviceService):
    rule = Rule(id="r1", type="system_degraded")
    engine = RuleEngine()
    engine.add(rule)
    monitor = MonitorEngine(engine, advice_svc)

    async def collector():
        return _snap(market_online=False)

    monitor.set_collector(collector)
    triggers = await monitor.tick()
    assert len(triggers) == 1
    alerts = await advice_svc.list_alerts()
    assert len(alerts) == 1


@pytest.mark.asyncio
async def test_engine_collector_failure_is_safe(advice_svc: AdviceService):
    engine = RuleEngine()
    monitor = MonitorEngine(engine, advice_svc)

    async def bad_collector():
        raise RuntimeError("采集挂了")

    monitor.set_collector(bad_collector)
    triggers = await monitor.tick()
    assert triggers == []  # 不崩溃，返回空


@pytest.mark.asyncio
async def test_engine_no_collector_returns_empty(advice_svc: AdviceService):
    engine = RuleEngine()
    monitor = MonitorEngine(engine, advice_svc)
    triggers = await monitor.tick()
    assert triggers == []


@pytest.mark.asyncio
async def test_engine_event_pusher_called(advice_svc: AdviceService):
    rule = Rule(id="r1", type="system_degraded")
    engine = RuleEngine()
    engine.add(rule)
    pushed: list[dict] = []
    monitor = MonitorEngine(engine, advice_svc,
                            event_pusher=lambda e: pushed.append(e))

    async def collector():
        return _snap(market_online=False)

    monitor.set_collector(collector)
    await monitor.tick()
    assert len(pushed) == 1
    assert pushed[0]["type"] == "alert"
    assert pushed[0]["level"] == "P0"
