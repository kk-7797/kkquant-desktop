"""自我迭代与评估体系（M6，REQ-AGT-39～43、49）。"""

from __future__ import annotations

from .contracts import ContractReport, check_consistency
from .cost_report import UsageArchive, UsageRecord, UsageReport
from .degrade_recovery import DegradeRecovery, RecoveryReport
from .dryrun import DryRunFinding, DryRunReport, dry_run
from .gates import GateResult, QualityGate, QualityMetrics
from .release import ReleaseDecision, ReleaseGate, ReleaseInputs
from .samples import (
    SAMPLE_CATEGORIES,
    EvalSample,
    SampleSet,
    build_default_samples,
)

__all__ = [
    "ContractReport",
    "check_consistency",
    "UsageArchive",
    "UsageRecord",
    "UsageReport",
    "DegradeRecovery",
    "RecoveryReport",
    "DryRunFinding",
    "DryRunReport",
    "dry_run",
    "GateResult",
    "QualityGate",
    "QualityMetrics",
    "ReleaseDecision",
    "ReleaseGate",
    "ReleaseInputs",
    "SAMPLE_CATEGORIES",
    "EvalSample",
    "SampleSet",
    "build_default_samples",
]
