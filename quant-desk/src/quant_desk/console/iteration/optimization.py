"""优化候选的影子评估与灰度回退（REQ-AGT-22、23）。

约束：候选不直接投产；先影子流量对比基线，通过后**人工确认**再灰度；
灰度期间错误率/时延劣化即时自动回退。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

__all__ = ["OptimizationCandidate", "ShadowResult", "ShadowEvaluator",
           "CanaryState", "CanaryController"]


@dataclass
class OptimizationCandidate:
    description: str
    affected_capability: str
    change_summary: str
    evidence: list[str] = field(default_factory=list)
    candidate_id: str = field(default_factory=lambda: f"opt-{uuid.uuid4().hex[:10]}")
    state: str = "draft"


@dataclass
class ShadowResult:
    passed: bool
    regressions: list[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)


class ShadowEvaluator:
    def __init__(self, success_min: float = 0.90, latency_max_ms: int = 500,
                 fp_ratio_max: float = 1.2) -> None:
        self.success_min = success_min
        self.latency_max_ms = latency_max_ms
        self.fp_ratio_max = fp_ratio_max

    def evaluate(self, baseline: dict, shadow: dict) -> ShadowResult:
        regressions: list[str] = []
        if shadow.get("success_rate", 0.0) < self.success_min:
            regressions.append(f"成功率 {shadow.get('success_rate')} < {self.success_min}")
        if shadow.get("p95_latency_ms", 0) > self.latency_max_ms:
            regressions.append(f"P95 时延 {shadow.get('p95_latency_ms')}ms 超限")
        base_fp = baseline.get("false_positive_rate", 0.0)
        shadow_fp = shadow.get("false_positive_rate", 0.0)
        if base_fp and shadow_fp > base_fp * self.fp_ratio_max:
            regressions.append("误报率超过基线 1.2 倍")
        return ShadowResult(passed=not regressions, regressions=regressions, metrics=shadow)


@dataclass
class CanaryState:
    candidate_id: str
    pct: int = 5
    state: str = "running"        # running | stable | rolled_back
    observations: int = 0
    reason: str = ""


class CanaryController:
    def __init__(self, error_rate_max: float = 0.02,
                 latency_max_ms: int = 500, min_observations: int = 5) -> None:
        self.error_rate_max = error_rate_max
        self.latency_max_ms = latency_max_ms
        self.min_observations = min_observations

    def start(self, candidate: OptimizationCandidate, shadow: ShadowResult,
              pct: int = 5) -> CanaryState:
        if not shadow.passed:
            raise PermissionError("影子评估未通过，禁止进入灰度")
        return CanaryState(candidate_id=candidate.candidate_id, pct=pct)

    def observe(self, state: CanaryState, *, error_rate: float,
                latency_ms: int) -> CanaryState:
        state.observations += 1
        if error_rate > self.error_rate_max:
            state.state = "rolled_back"
            state.reason = f"错误率 {error_rate} 超限，自动回退"
        elif latency_ms > self.latency_max_ms:
            state.state = "rolled_back"
            state.reason = f"时延 {latency_ms}ms 劣化，自动回退"
        return state

    def promote(self, state: CanaryState, approved_by: str) -> CanaryState:
        if not approved_by:
            raise PermissionError("灰度转正需人工确认")
        if state.state != "running":
            raise PermissionError(f"灰度状态为 {state.state}，不可转正")
        if state.observations < self.min_observations:
            raise PermissionError("灰度观测样本不足，暂不可转正")
        state.state = "stable"
        return state

    def rollback(self, state: CanaryState, reason: str) -> CanaryState:
        state.state = "rolled_back"
        state.reason = reason
        return state
