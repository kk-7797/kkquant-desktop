"""阶段门禁（REQ-AGT-49）：全部评估项通过才允许发布。"""
from __future__ import annotations

from dataclasses import dataclass, fields

__all__ = ["ReleaseInputs", "ReleaseDecision", "ReleaseGate"]


@dataclass
class ReleaseInputs:
    samples_valid: bool = False
    quality_passed: bool = False
    contracts_ok: bool = False
    dryrun_ok: bool = False
    degrade_recovered: bool = False
    cost_report_ready: bool = False
    shadow_passed: bool = False
    canary_stable: bool = False


@dataclass
class ReleaseDecision:
    allowed: bool
    checklist: dict[str, bool]
    blockers: list[str]


class ReleaseGate:
    def evaluate(self, inputs: ReleaseInputs) -> ReleaseDecision:
        checklist = {f.name: bool(getattr(inputs, f.name)) for f in fields(inputs)}
        blockers = [name for name, ok in checklist.items() if not ok]
        return ReleaseDecision(allowed=not blockers, checklist=checklist, blockers=blockers)
