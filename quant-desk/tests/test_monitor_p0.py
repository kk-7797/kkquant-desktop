"""三类 P0 规则接线（W4-2）与超限合并汇总（W4-3）测试。

锁住三件事：
1. 止损触及 / 通道掉线 / 额度耗尽 三条 P0 开箱即用（不依赖用户先建规则）；
2. 非交易时段的健康检查也走冷却与上限，不能一夜写几百条；
3. 单日灌 50 条同类事件，实际推送 ≤3 条 + 1 条汇总。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.advice import AdviceService, AdviceStore
from quant_desk.monitor import (
    Rule,
    RuleEngine,
    MarketSnapshot,
    MonitorEngine,
    QuoteData,
    ensure_default_rules,
    sync_stop_loss_rules,
)


def _snap(**kw) -> MarketSnapshot:
    return MarketSnapshot(**kw)


# --- 默认 P0 规则 ---------------------------------------------------------

def test_ensure_default_rules_adds_two_p0_and_is_idempotent():
    engine = RuleEngine()
    added = ensure_default_rules(engine)
    types = {r.type for r in added}
    assert types == {"system_degraded", "risk_cap_usage"}
    assert all(r.level == "P0" for r in added)

    again = ensure_default_rules(engine)
    assert again == []  # 已存在不重复添加


def test_ensure_default_rules_keeps_user_edited_threshold():
    engine = RuleEngine()
    ensure_default_rules(engine)
    rule = engine.rules["rule-default-risk-cap-usage"]
    rule.params["pct"] = 95.0
    ensure_default_rules(engine)
    assert engine.rules["rule-default-risk-cap-usage"].params["pct"] == 95.0


def test_sync_stop_loss_rules_creates_and_disables():
    engine = RuleEngine()
    created = sync_stop_loss_rules(engine, {"600519": 1600.0, "000001": 10.0})
    assert len(created) == 2
    assert engine.rules["rule-stop-600519"].level == "P0"
    assert engine.rules["rule-stop-600519"].target == "600519"

    # 标的止损位消失 → 规则停用而不是删除（保留历史告警的 rule_id 关联）
    sync_stop_loss_rules(engine, {"600519": 1600.0})
    assert engine.rules["rule-stop-000001"].enabled is False
    assert engine.rules["rule-stop-600519"].enabled is True


# --- 三类 P0 实际触发 -----------------------------------------------------

_p0_snap_trading = dict(
    quotes={"600519": QuoteData("600519", 1590.0)},
    stop_losses={"600519": 1600.0},
)


def test_stop_loss_rule_triggers_p0():
    engine = RuleEngine()
    sync_stop_loss_rules(engine, {"600519": 1600.0})
    triggers = engine.evaluate(_snap(**_p0_snap_trading))
    assert len(triggers) == 1
    assert triggers[0].level == "P0"
    assert "止损" in triggers[0].message


def test_system_degraded_triggers_p0():
    engine = RuleEngine()
    ensure_default_rules(engine)
    engine._started_at -= 300          # 过掉 120s 启动宽限，才算真实掉线
    # 默认规则是边沿触发（2026-11-21）：先来一帧正常，再掉线，才产警
    engine.evaluate(_snap(market_online=True))
    triggers = engine.evaluate(_snap(market_online=False))
    assert len(triggers) == 1
    assert triggers[0].level == "P0"
    assert "离线" in triggers[0].message


def test_risk_cap_usage_triggers_p0_at_80pct():
    engine = RuleEngine()
    ensure_default_rules(engine)
    below = engine.evaluate(_snap(risk_used_pct=70.0))
    assert below == []
    triggers = engine.evaluate(_snap(risk_used_pct=85.0))
    assert len(triggers) == 1
    assert triggers[0].level == "P0"


# --- 非交易时段健康检查也受防骚扰约束 --------------------------------------

@pytest.fixture
async def advice_svc(tmp_path: Path) -> AdviceService:
    return AdviceService(AdviceStore(tmp_path / "mon.db"))


@pytest.mark.asyncio
async def test_health_check_respects_cooldown(advice_svc: AdviceService):
    engine = RuleEngine()
    ensure_default_rules(engine)
    engine._started_at -= 300          # 启动宽限内不发告警，这里要测的是冷却
    monitor = MonitorEngine(engine, advice_svc)

    state = {"online": True}

    async def collector():
        return _snap(market_online=state["online"])

    monitor.set_collector(collector)
    # 先在线，再掉线：掉线那一次写一条；持续离线不再写（边沿触发 + 冷却双保险）
    await monitor._check_system_health()
    state["online"] = False
    await monitor._check_system_health()
    await monitor._check_system_health()
    alerts = await advice_svc.list_alerts()
    assert len(alerts) == 1  # 同一状态不重复写库
    assert alerts[0].level == "P0"


# --- 超限合并汇总（W4-3）--------------------------------------------------

def test_50_same_events_push_at_most_3_plus_one_digest():
    rule = Rule(id="r1", type="system_degraded",
                cooldown_secs=0, daily_limit=3)
    engine = RuleEngine()
    engine.add(rule)

    sent = 0
    digests = 0
    for _ in range(50):
        triggers = engine.evaluate(_snap(market_online=False))
        for t in triggers:
            if "已合并" in t.message:
                digests += 1
            else:
                sent += 1
    assert sent == 3
    assert digests == 1
    assert len(engine.evaluate(_snap(market_online=False))) == 0  # 汇总也只发一次


def test_digest_not_sent_when_only_cooldown_blocks():
    """冷却挡下的是重复，不是"超限"，不该产生汇总。"""
    rule = Rule(id="r1", type="system_degraded",
                cooldown_secs=3600, daily_limit=3)
    engine = RuleEngine()
    engine.add(rule)
    engine.evaluate(_snap(market_online=False))
    assert engine.evaluate(_snap(market_online=False)) == []
