"""告警「为什么推给我」单测（W6-3）。

四条必须钉住的：
1. 解释里给的是**当时落库的值**，不是重新计算的现值；
2. 规则被删掉时，必须说"阈值无法追溯"，不能编一个阈值出来；
3. 合并汇总那条也要能解释成"合并汇总"，不能说得像一次新的命中；
4. 防骚扰计数来自 RuleEngine 的真实计数，不是另算一套。
"""
from __future__ import annotations

import time

from quant_desk.monitor import (MarketSnapshot, QuoteData, Rule, RuleEngine,
                                explain_alert)


def _alert(**over) -> dict:
    base = {
        "id": "alt-1",
        "rule_id": "rule-stop-600519",
        "symbol": "600519",
        "level": "P0",
        "triggered_at": "2026-11-10T10:02:00",
        "trigger_value": "price=1700.0,stop=1710.0",
        "message": "600519 触及止损位 1710.0（现价 1700.0）",
        "delivered_channels": "desk,desktop",
    }
    base.update(over)
    return base


def _rule(**over) -> dict:
    base = {
        "id": "rule-stop-600519",
        "type": "stop_loss_hit",
        "target": "600519",
        "params": {},
        "cooldown_secs": 1800,
        "daily_limit": 3,
        "level": "P0",
        "channels": ["desk", "desktop"],
        "enabled": True,
    }
    base.update(over)
    return base


def test_stop_loss_explains_condition_level_and_values():
    res = explain_alert(_alert(), _rule(), {"pushed_today": 1, "suppressed_today": 0})
    assert res["rule_label"] == "止损被击穿"
    assert res["rule_exists"] is True
    assert "止损位" in res["condition"]
    assert res["level"] == "P0"
    assert "已经发生的亏损" in res["level_reason"]
    # 数值原样给出，不做单位换算、不四舍五入
    labels = {v["key"]: v["value"] for v in res["values"]}
    assert labels["price"] == "1700.0"
    assert labels["stop"] == "1710.0"
    assert res["channels"] == ["desk", "desktop"]
    assert "P0" in res["summary"]
    assert "1/3" in res["summary"]


def test_deleted_rule_says_threshold_not_traceable():
    res = explain_alert(_alert(), None, {})
    assert res["rule_exists"] is False
    assert "不存在" in res["condition"]
    assert "阈值已无法追溯" in res["condition"]
    assert "止损位" not in res["condition"]  # 不许编出"你设了止损位"
    assert res["throttle"]["daily_limit"] == 0


def test_digest_alert_is_named_as_digest():
    res = explain_alert(
        _alert(trigger_value="merged=4,limit=3",
               message="600519 同类告警今日已超过 3 条，后续 4 条已合并"),
        _rule(), {"pushed_today": 3, "suppressed_today": 4})
    assert res["is_digest"] is True
    assert "合并汇总" in res["summary"]
    assert "合并 4 条" in res["summary"]


def test_unknown_type_falls_back_without_fabricating():
    res = explain_alert(_alert(rule_id="rule-x", level="P1"),
                        _rule(id="rule-x", type="", level="P1"), {})
    assert res["rule_label"] == "未知规则"
    assert "没有额外分级依据" in res["level_reason"]


def test_level_mismatch_is_stated_not_hidden():
    """规则被改过级别后，历史告警不能拿新级别解释旧推送。"""
    res = explain_alert(_alert(level="P0"), _rule(level="P2"), {})
    assert res["level"] == "P0"
    assert "P2" in res["level_reason"] and "P0" in res["level_reason"]


def test_stats_follows_real_engine_counters():
    engine = RuleEngine()
    engine.add(Rule(id="rule-drop", type="price_drop_pct", target="600519",
                    params={"pct": 3.0}, cooldown_secs=10, daily_limit=2, level="P1"))
    snap = MarketSnapshot(quotes={"600519": QuoteData(symbol="600519", price=96.0,
                                                      prev_close=100.0)})
    now = time.time()
    fired = engine.evaluate(snap)
    assert len(fired) == 1

    st = engine.stats("rule-drop", "600519", now=now)
    assert st["pushed_today"] == 1
    assert st["suppressed_today"] == 0
    assert st["cooldown_remaining_secs"] > 0

    res = explain_alert(
        _alert(rule_id="rule-drop", symbol="600519", level="P1",
               trigger_value="drop=4.00%,pct=3.0%"),
        engine.rules["rule-drop"].model_dump(), st)
    assert res["rule_label"] == "盘中跌幅超阈值"
    assert "4.00%" in res["summary"] or any(v["value"] == "4.00%" for v in res["values"])
    assert "1/2" in res["summary"]
