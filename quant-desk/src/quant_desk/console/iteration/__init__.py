"""自我迭代：候选 → 影子评估 → 灰度 → 回退（REQ-AGT-22、23）。"""

from __future__ import annotations

from .optimization import (
    CanaryController,
    CanaryState,
    OptimizationCandidate,
    ShadowEvaluator,
    ShadowResult,
)

__all__ = ["CanaryController", "CanaryState", "OptimizationCandidate",
           "ShadowEvaluator", "ShadowResult"]
