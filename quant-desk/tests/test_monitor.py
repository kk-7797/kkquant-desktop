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


def test_trading_hours_respects_holidays(tmp_path):
    """长假的工作日照样不是交易时段——否则运行实例会在休市日 tick、生成下单意图。"""
    from quant_desk.clients.hours import set_holiday_source
    from quant_desk.trading_calendar import save_holidays

    save_holidays(tmp_path, ["2026-10-01", "2026-10-02"])
    set_holiday_source(tmp_path)
    try:
        # 2026-10-01 周四、10-02 周五：都是工作日，但在节假日里
        assert not is_trading_hours(datetime(2026, 10, 1, 10, 30))
        assert not is_trading_hours(datetime(2026, 10, 2, 14, 0))
        # 节假日之外的工作日不受影响
        assert is_trading_hours(datetime(2026, 10, 9, 10, 30))
    finally:
        set_holiday_source(None)
    # 没有来源时退回纯周一~周五：读不到日历不该让判定更激进
    assert is_trading_hours(datetime(2026, 10, 1, 10, 30))


def test_holiday_cache_follows_file_changes(tmp_path):
    """文件改了、不用重启：按 mtime 自动重读（写入方可能是另一个进程）。"""
    import os
    import time

    from quant_desk.clients.hours import current_holidays, set_holiday_source
    from quant_desk.trading_calendar import save_holidays

    save_holidays(tmp_path, ["2026-10-01"])
    set_holiday_source(tmp_path)
    try:
        assert current_holidays() == frozenset({"2026-10-01"})
        time.sleep(0.01)
        save_holidays(tmp_path, ["2026-10-01", "2026-10-02"])
        os.utime(tmp_path / "trading_holidays.json", None)
        assert current_holidays() == frozenset({"2026-10-01", "2026-10-02"})
        # 文件被删掉也不该抛：当作没有节假日
        (tmp_path / "trading_holidays.json").unlink()
        assert current_holidays() == frozenset()
    finally:
        set_holiday_source(None)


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


def test_system_degraded_edge_only_skips_startup_offline():
    """开机就离线不再写 P0（默认规则 2026-11-21 起 edge_only）。"""
    rule = Rule(id="r-edge", type="system_degraded", params={"edge_only": True})
    engine = RuleEngine()
    engine.add(rule)
    # 首帧就是离线：状态条会常驻展示，不该再产生告警
    assert engine.evaluate(_snap(market_online=False)) == []


def test_system_degraded_startup_probe_flip_is_not_an_event():
    """启动宽限：探测结果从"未探测(ok)"翻成"离线"是启动噪声，120s 内不告警。"""
    rule = Rule(id="r-edge", type="system_degraded",
                params={"edge_only": True}, cooldown_secs=0)
    engine = RuleEngine()
    engine.add(rule)
    assert engine.evaluate(_snap(market_online=True)) == []
    # 网关探测刚跑完就报离线：这是"还没连上"，不是掉线
    assert engine.evaluate(_snap(market_online=False)) == []
    # 宽限期内持续离线也不补报
    assert engine.evaluate(_snap(market_online=False)) == []


def test_system_degraded_edge_only_fires_on_transition():
    """正常 → 掉线 只报一次；持续离线不重复（启动宽限过后）。"""
    rule = Rule(id="r-edge", type="system_degraded",
                params={"edge_only": True}, cooldown_secs=0)
    engine = RuleEngine()
    engine.add(rule)
    engine._started_at -= 300          # 假装引擎已跑过 5 分钟，进入正常判定
    assert engine.evaluate(_snap(market_online=True)) == []
    dropped = engine.evaluate(_snap(market_online=False))
    assert len(dropped) == 1
    assert "行情网关" in dropped[0].message
    # 同一状态持续：不再告警
    assert engine.evaluate(_snap(market_online=False)) == []
    # 恢复后再次掉线：算新事件，再报一次
    assert engine.evaluate(_snap(market_online=True)) == []
    assert len(engine.evaluate(_snap(market_online=False))) == 1


def test_system_degraded_market_recovery_does_not_realarm_trader():
    """行情网关恢复不能让「受控端离线」再报一次（2026-11-24 13:24 的复现）。

    FQGate 13:24:40 启动，4 秒后写了一条「受控端 离线」——受控端从头到尾没上线，
    只是状态串从 degraded:market+trader 变成 degraded:trader。边沿必须按维度判，
    否则网关每次启动都重新武装一次受控端告警。
    """
    rule = Rule(id="r-edge", type="system_degraded",
                params={"edge_only": True}, cooldown_secs=0)
    engine = RuleEngine()
    engine.add(rule)
    engine._started_at -= 300
    # 先跑一帧"都正常"，建立基线（首帧永远是基线，不告警）
    assert engine.evaluate(_snap(market_online=True, trader_online=True)) == []
    both = engine.evaluate(_snap(market_online=False, trader_online=False))
    assert len(both) == 1
    assert "行情网关" in both[0].message and "受控端" in both[0].message
    # 网关恢复、受控端仍离线：不是新事件，不报
    assert engine.evaluate(_snap(market_online=True, trader_online=False)) == []
    # 受控端恢复后再掉线：这才是新事件，且文案只讲受控端
    assert engine.evaluate(_snap(market_online=True, trader_online=True)) == []
    dropped = engine.evaluate(_snap(market_online=True, trader_online=False))
    assert len(dropped) == 1
    assert dropped[0].message == "受控端 离线"


def test_system_degraded_ignores_trader_when_not_expected():
    """单机模式（没配实盘账户 / 没有本地交易端）不该把受控端离线算成故障。"""
    rule = Rule(id="r-edge", type="system_degraded",
                params={"edge_only": True}, cooldown_secs=0)
    engine = RuleEngine()
    engine.add(rule)
    engine._started_at -= 300
    snap = _snap(market_online=True, trader_online=False, trader_expected=False)
    assert engine.evaluate(snap) == []


def test_ensure_default_rules_migrates_edge_only():
    """升级用户的旧 monitor_rules.json 没有 edge_only，启动时必须补上。"""
    from quant_desk.monitor import ensure_default_rules
    engine = RuleEngine()
    engine.add(Rule(id="rule-default-system-degraded",
                    type="system_degraded", params={}))
    changed = ensure_default_rules(engine)
    # 缺的两条都会补：迁移旧的掉线规则 + 新增额度规则
    assert any(r.id == "rule-default-system-degraded" for r in changed)
    assert engine.rules["rule-default-system-degraded"].params["edge_only"] is True


def test_ensure_default_rules_migrates_legacy_system_degraded():
    """不仅是默认 id，任何历史 system_degraded 规则都要补 edge_only。"""
    from quant_desk.monitor import ensure_default_rules
    engine = RuleEngine()
    engine.add(Rule(id="rule-test01", type="system_degraded", params={},
                    level="P1"))
    changed = ensure_default_rules(engine)
    assert engine.rules["rule-test01"].params["edge_only"] is True
    assert any(r.id == "rule-test01" for r in changed)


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
