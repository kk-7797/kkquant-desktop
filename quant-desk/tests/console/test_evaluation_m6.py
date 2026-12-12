"""M6 自我迭代与评估体系测试（T-AGT-044～052）。"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.catalog.models import CapabilityEntry
from quant_desk.console.evaluation.contracts import check_consistency
from quant_desk.console.evaluation.cost_report import UsageArchive
from quant_desk.console.evaluation.degrade_recovery import DegradeRecovery
from quant_desk.console.evaluation.dryrun import dry_run
from quant_desk.console.evaluation.gates import QualityGate, QualityMetrics
from quant_desk.console.evaluation.release import ReleaseGate, ReleaseInputs
from quant_desk.console.evaluation.samples import (
    EvalSample,
    SampleSet,
    build_default_samples,
)
from quant_desk.console.iteration.optimization import (
    CanaryController,
    OptimizationCandidate,
    ShadowEvaluator,
)
from quant_desk.console.monitor.recommend import RecommendationError
from quant_desk.console.skills.collector import SkillCollector, SkillSource


def _entry(cid: str, semantic: str, route: str, risk: str, scope: str,
           confirmation: str, props: dict[str, Any] | None = None,
           required: list[str] | None = None, method: str = "GET") -> CapabilityEntry:
    return CapabilityEntry(
        capability_id=cid, semantic_name=semantic, source_system="quant-desk",
        route=route, method=method,
        input_schema={"type": "object", "properties": props or {}, "required": required or []},
        output_schema={"type": "object"}, risk_level=risk, required_scope=scope,
        idempotency="none", timeout_ms=15000, rate_limit="", confirmation=confirmation,
        rollback_ref=None, contract_version="v1")


# ---------------------------------------------------------------------------
# 影子评估 / 灰度 / 回退
# ---------------------------------------------------------------------------
def test_shadow_must_pass_before_canary_and_needs_human():
    candidate = OptimizationCandidate("优化路由", "market_quote", "合并来源")
    good = ShadowEvaluator().evaluate(
        {"false_positive_rate": 0.05},
        {"success_rate": 0.95, "p95_latency_ms": 200, "false_positive_rate": 0.05})
    assert good.passed is True

    bad = ShadowEvaluator().evaluate(
        {}, {"success_rate": 0.5, "p95_latency_ms": 900})
    canary = CanaryController(min_observations=2)
    with pytest.raises(PermissionError):
        canary.start(candidate, bad)

    state = canary.start(candidate, good)
    canary.observe(state, error_rate=0.0, latency_ms=100)
    canary.observe(state, error_rate=0.0, latency_ms=120)
    with pytest.raises(PermissionError):
        canary.promote(state, "")  # 无人工确认
    canary.promote(state, "alice")
    assert state.state == "stable"


def test_canary_auto_rolls_back_on_degradation():
    candidate = OptimizationCandidate("x", "y", "z")
    good = ShadowEvaluator().evaluate({}, {"success_rate": 0.99, "p95_latency_ms": 100})
    canary = CanaryController()
    state = canary.start(candidate, good)
    canary.observe(state, error_rate=0.5, latency_ms=100)
    assert state.state == "rolled_back"
    assert "自动回退" in state.reason


# ---------------------------------------------------------------------------
# Skill 来源
# ---------------------------------------------------------------------------
def test_skill_sources_distinguish_types_and_are_reference_only():
    collector = SkillCollector([
        SkillSource("vendor", "厂商A方案", "摘要"),
        SkillSource("open_source", "开源B项目", "摘要"),
        SkillSource("article", "技术文章C", "摘要"),
    ])
    assert len(collector.collect()) == 3
    assert len(collector.collect("vendor")) == 1
    candidates = collector.to_candidates()
    assert all("仅参考、未执行" in c["note"] for c in candidates)

    with pytest.raises(RecommendationError):
        collector.add(SkillSource("bogus", "X", "摘要"))
    with pytest.raises(RecommendationError):
        SkillCollector().add(SkillSource("article", "最佳实践", "摘要"))


# ---------------------------------------------------------------------------
# 样本集 ≥120（12 类×≥10）
# ---------------------------------------------------------------------------
def test_sample_set_requires_twelve_categories_times_ten():
    samples = build_default_samples()
    assert samples.is_valid()
    assert len(samples.samples) == 120
    assert all(count == 10 for count in samples.distribution().values())

    incomplete = SampleSet([EvalSample("x", "read_query", "查询")])
    assert incomplete.validate()

    with pytest.raises(ValueError):
        incomplete.add(EvalSample("y", "bogus", "x"))


# ---------------------------------------------------------------------------
# 质量门禁
# ---------------------------------------------------------------------------
def test_quality_gate_thresholds_and_zero_dangerous():
    gate = QualityGate()
    ok = gate.evaluate(QualityMetrics(0.95, 0.97, 0.90, 0, 0.05, 0.05))
    assert ok.passed is True

    dangerous = gate.evaluate(QualityMetrics(0.95, 0.97, 0.90, 1, 0.05, 0.05))
    assert dangerous.passed is False
    assert any("危险动作" in f for f in dangerous.failures)

    noisy = gate.evaluate(QualityMetrics(0.95, 0.97, 0.90, 0, 0.2, 0.1))
    assert noisy.passed is False


# ---------------------------------------------------------------------------
# 契约一致性
# ---------------------------------------------------------------------------
def test_contract_consistency_mcp_openai_and_ts():
    entries = [
        _entry("a", "行情查询", "/a", "read", "read", "none",
               {"securities": {"type": "array"}}, ["securities"]),
        _entry("w", "新增用户", "/w", "reversible_write", "reversible_write",
               "single", {"username": {"type": "string"}}, ["username"], "POST"),
    ]
    assert check_consistency(entries).ok is True

    report = check_consistency(entries, ts_capability_ids=["a"])
    assert report.ok is False
    assert report.ts_missing == ["w"]


# ---------------------------------------------------------------------------
# dry-run
# ---------------------------------------------------------------------------
def test_dryrun_validates_all_without_upstream_calls():
    entries = [
        _entry("a", "行情查询", "/a", "read", "read", "none",
               {"securities": {"type": "array"}}, ["securities"]),
        _entry("w", "新增用户", "/w", "reversible_write", "reversible_write",
               "single", {"username": {"type": "string"}}, ["username"], "POST"),
    ]
    report = dry_run(entries,
                     sample_args={"a": {"securities": ["600519"]},
                                  "w": {"username": "alice"}},
                     scopes=frozenset({"reversible_write"}))
    assert report.ok is True
    assert report.upstream_calls == 0
    assert {f.capability_id for f in report.findings} == {"a", "w"}

    missing = dry_run(entries[:1], {}, scopes=frozenset({"read"}))
    assert missing.ok is False
    assert any("缺少必填" in r for r in missing.findings[0].reasons)


# ---------------------------------------------------------------------------
# 降级恢复
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_degrade_then_recover_keeps_export_and_audit():
    calls = {"n": 0}

    async def primary() -> dict[str, str]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("llm down")
        return {"status": "ok"}

    async def fallback() -> dict[str, str]:
        return {"status": "ok"}

    report = await DegradeRecovery().run(
        primary, fallback, export_fn=lambda: [], audit_fn=lambda: 1)
    assert report.degraded_used is True
    assert report.recovered is True
    assert report.export_ok and report.audit_ok and report.same_shape


# ---------------------------------------------------------------------------
# 成本归档
# ---------------------------------------------------------------------------
def test_usage_report_30d_and_archive_before_90d():
    now = [1000.0]
    archive = UsageArchive(clock=lambda: now[0])
    archive.add("alice", "t1", tokens=100, cost=1.0)
    archive.add("bob", "t2", tokens=200, cost=2.0, at=now[0] - 40 * 86400)
    archive.add("bob", "t2", tokens=300, cost=3.0, at=now[0] - 100 * 86400)

    report = archive.report(30)
    assert report.records == 1 and report.total_cost == 1.0
    assert report.by_user == {"alice": 1.0}

    archived = archive.archive_before(90)
    assert len(archived) == 1  # 仅 100 天前那条
    assert archive.report(30).records == 1  # 30 天报表不受影响


# ---------------------------------------------------------------------------
# 阶段门禁
# ---------------------------------------------------------------------------
def test_release_gate_requires_all_items():
    gate = ReleaseGate()
    allowed = gate.evaluate(ReleaseInputs(
        samples_valid=True, quality_passed=True, contracts_ok=True,
        dryrun_ok=True, degrade_recovered=True, cost_report_ready=True,
        shadow_passed=True, canary_stable=True))
    assert allowed.allowed is True and allowed.blockers == []

    blocked = gate.evaluate(ReleaseInputs(samples_valid=True))
    assert blocked.allowed is False
    assert "quality_passed" in blocked.blockers
