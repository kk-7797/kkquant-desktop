"""M4 监控/建议/记忆知识测试（T-AGT-030～036）。"""
from __future__ import annotations

import pytest

from quant_desk.console.memory.knowledge import KnowledgeBase, KnowledgeItem
from quant_desk.console.memory.store import (
    MemoryRejected,
    MemoryStore,
    system_facts,
)
from quant_desk.console.monitor.collector import MetricsCollector
from quant_desk.console.monitor.detector import AnomalyDetector
from quant_desk.console.monitor.metrics import MetricDefinition, MetricError, default_registry
from quant_desk.console.monitor.recommend import (
    RecommendationError,
    RecommendService,
    SkillCandidate,
)
from quant_desk.console.monitor.trigger import AlertPolicy, RecommendTrigger, separate
from quant_desk.console.observability.cost import (
    AgentMetrics,
    CostTracker,
    QuotaManager,
)


# ---------------------------------------------------------------------------
# 指标注册表
# ---------------------------------------------------------------------------
def test_default_registry_covers_five_groups():
    registry = default_registry()
    groups = {d.group for d in registry.list()}
    assert groups == {"service", "trade", "market", "consistency", "agent"}
    assert all(d.period_secs >= 10 and d.description for d in registry.list())


def test_registry_rejects_short_period_and_missing_description():
    registry = default_registry()
    with pytest.raises(MetricError):
        registry.register(MetricDefinition("x.y.z", "service", "ms", 5, "static", "说明"))
    with pytest.raises(MetricError):
        registry.register(MetricDefinition("x.y.w", "service", "ms", 10, "static", ""))


@pytest.mark.asyncio
async def test_collector_isolates_single_service_failure():
    registry = default_registry()
    collector = MetricsCollector(registry)

    async def _ok() -> int:
        return 1

    async def _boom() -> int:
        raise RuntimeError("down")

    result = await collector.collect({
        "service.upstream.health": _ok,
        "trade.order.success_rate": _boom,
    })
    assert result.values["service.upstream.health"] == 1
    assert result.values["trade.order.success_rate"] is None
    assert "trade.order.success_rate" in result.errors


# ---------------------------------------------------------------------------
# 异常检测与误报抑制
# ---------------------------------------------------------------------------
def test_detector_cooldown_merges_one_minute_duplicates():
    now = [1000.0]
    detector = AnomalyDetector(clock=lambda: now[0])
    first = detector.evaluate("m", 10, 5)
    assert first is not None and first.occurrences == 1
    assert detector.evaluate("m", 11, 5) is None
    assert first.occurrences == 2
    now[0] += 61
    assert detector.evaluate("m", 12, 5) is not None


def test_detector_warmup_suppresses_probe_alerts():
    now = [1000.0]
    detector = AnomalyDetector(clock=lambda: now[0])
    now[0] += 10
    assert detector.evaluate("probe.metric", 100, 1, probe=True) is None
    now[0] += 200
    assert detector.evaluate("probe.metric", 100, 1, probe=True) is not None


def test_detector_baseline_and_composite_merge():
    now = [1000.0]
    detector = AnomalyDetector(clock=lambda: now[0])
    event = detector.evaluate_baseline("trade.order.success_rate", 50, 90,
                                       tolerance_pct=10, higher_is_bad=False)
    assert event is not None and event.kind == "baseline"
    now[0] += 100
    second = detector.evaluate("market.feed.disconnect", 1, 0, kind="static")
    merged = detector.merge_composite([event, second], "market_order_combo")
    assert merged is not None and merged.kind == "composite"
    assert set(merged.merged_from) == {"trade.order.success_rate", "market.feed.disconnect"}


# ---------------------------------------------------------------------------
# 七字段建议
# ---------------------------------------------------------------------------
def test_recommendation_seven_fields_valid():
    service = RecommendService()
    item = service.build(
        evidence=["trade.order.success_rate 低于基线 12%"],
        impact="委托失败率上升", action="检查上游通道并重试一次",
        risk_level="medium", rollbackability="reversible", confidence="medium")
    assert set(item.to_dict()) == {
        "evidence", "impact", "action", "risk_level", "rollbackability",
        "confidence", "data_gap"}


def test_recommendation_rejects_auto_execute_and_high_with_data_gap():
    service = RecommendService()
    with pytest.raises(RecommendationError):
        service.build(evidence=["x"], impact="y", action="自动执行降档",
                      risk_level="medium", rollbackability="reversible", confidence="medium")
    with pytest.raises(RecommendationError):
        service.build(evidence=[], impact="y", action="检查", risk_level="medium",
                      rollbackability="reversible", confidence="high", data_gap="缺指标")
    with pytest.raises(RecommendationError):
        service.build(evidence=[], impact="y", action="检查", risk_level="medium",
                      rollbackability="reversible", confidence="medium")


def test_skill_candidate_source_type_and_no_best_practice():
    service = RecommendService()
    candidate = SkillCandidate(name="某厂商方案", source_type="vendor", maturity="GA",
                               license="商业", integration_cost="中", fit="高")
    data = service.candidate_dict(candidate)
    assert data["note"] == "仅参考、未执行"
    with pytest.raises(RecommendationError):
        service.candidate_dict(SkillCandidate("x", "bogus", "GA", "MIT", "低", "高"))
    with pytest.raises(RecommendationError):
        service.candidate_dict(SkillCandidate("最佳实践方案", "article", "GA", "MIT", "低", "高"))


# ---------------------------------------------------------------------------
# 仅主动询问 + 告警/建议分离
# ---------------------------------------------------------------------------
def test_recommendation_only_returned_on_explicit_inquiry():
    service = RecommendService()
    item = service.build(evidence=["x"], impact="y", action="检查", risk_level="low",
                         rollbackability="reversible", confidence="medium")
    trigger = RecommendTrigger()
    assert trigger.gate("帮我买入 600519", [item]) == []
    assert trigger.gate("为什么持仓集中度这么高？", [item]) == [item]


def test_alert_and_recommendation_separated_and_high_risk_broadcast():
    alert = AlertPolicy.new_alert("trade.order.success_rate", "critical", "成功率骤降")
    policy = AlertPolicy(broadcast_high_risk=False)
    assert policy.should_broadcast(alert) is False
    policy.broadcast_high_risk = True
    assert policy.should_broadcast(alert) is True
    alerts, recs = separate([alert], [])
    assert alerts[0] is alert and recs == []
    assert not hasattr(alert, "action")  # 告警不夹带建议动作


# ---------------------------------------------------------------------------
# 记忆分层 / 删除 / system_fact
# ---------------------------------------------------------------------------
def test_memory_put_list_delete_and_sensitive_reject():
    store = MemoryStore()
    item = store.put("preference", "t1", "alice", "theme", "dark", source="user")
    assert store.get(item.item_id).value == "dark"
    assert store.list(user="alice")[0].key == "theme"

    with pytest.raises(MemoryRejected):
        store.put("preference", "t1", "alice", "token", "secret")

    store.soft_delete(item.item_id, requester="alice")
    assert store.list(user="alice") == []
    assert store.get(item.item_id).audit[-1]["action"] == "delete"


def test_system_fact_is_readonly_view():
    store = MemoryStore()
    with pytest.raises(MemoryRejected):
        store.put("system_fact", "t1", "alice", "anything", "v")

    class _Entry:
        capability_id = "market_quote"
        risk_level = "read"
        required_scope = "read"
        source_system = "quant-desk"

    facts = system_facts([_Entry()])
    assert facts["market_quote"]["risk_level"] == "read"


# ---------------------------------------------------------------------------
# 知识库：出处/实时优先/过期
# ---------------------------------------------------------------------------
def test_knowledge_realtime_preferred_and_marks_stale():
    now = [1000.0]
    kb = KnowledgeBase(clock=lambda: now[0], stale_after_secs=60)
    kb.add(KnowledgeItem("k1", "行情延迟", "调整采集周期", source="内部文档",
                         updated_at=now[0]))
    answer = kb.search("行情延迟", realtime_value="当前延迟 30ms", realtime_source="live")
    assert answer.used_realtime is True and answer.stale is True
    assert answer.content == "当前延迟 30ms"

    now[0] += 120
    doc = kb.search("行情延迟")
    assert doc.stale is True and doc.used_realtime is False


# ---------------------------------------------------------------------------
# 成本 / 配额 / 七项 Agent 指标
# ---------------------------------------------------------------------------
def test_cost_quota_and_agent_metrics():
    tracker = CostTracker(price_in_per_1k=1.0, price_out_per_1k=2.0)
    cost = tracker.record("alice", "t1", prompt_tokens=1000, completion_tokens=500)
    assert cost == 2.0
    assert tracker.summary("alice")["cost"] == 2.0

    quota = QuotaManager(daily_limit_cost=2.0)
    assert quota.check(1.99).allowed is True
    assert quota.check(2.0).allowed is False

    metrics = AgentMetrics()
    metrics.record_tool(True, 100)
    metrics.record_tool(False, 300)
    metrics.record_denial()
    metrics.record_confirm_rejection()
    metrics.record_rollback()
    metrics.record_llm_cost(2.0)
    snap = metrics.snapshot()
    assert snap["tool_calls"] == 2 and snap["success_rate"] == 0.5
    assert snap["denials"] == 1 and snap["rollbacks"] == 1 and snap["llm_cost"] == 2.0
    assert snap["p95_latency_ms"] >= 100
