"""dry-run 回归（REQ-AGT-42）：全能力走参数与权限校验，不发起真实上游调用。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...catalog.risk import required_confirmation
from ..scope import scope_covers
from ..validate.schema_check import missing_required, validate_args

__all__ = ["DryRunFinding", "DryRunReport", "dry_run"]


@dataclass
class DryRunFinding:
    capability_id: str
    ok: bool
    risk_level: str
    required_confirmation: str
    requires_dual_sign: bool
    reasons: list[str] = field(default_factory=list)


@dataclass
class DryRunReport:
    findings: list[DryRunFinding] = field(default_factory=list)
    upstream_calls: int = 0

    @property
    def ok(self) -> bool:
        return all(f.ok for f in self.findings) and self.upstream_calls == 0


def dry_run(entries: list[Any], sample_args: dict[str, dict[str, Any]] | None = None,
            scopes: frozenset[str] = frozenset({"read"}),
            upstream_calls: int = 0) -> DryRunReport:
    sample_args = sample_args or {}
    findings: list[DryRunFinding] = []
    for entry in entries:
        args = sample_args.get(entry.capability_id, {})
        reasons: list[str] = []
        for name in missing_required(entry.input_schema, args):
            reasons.append(f"缺少必填：{name}")
        for error in validate_args(entry.input_schema, args):
            reasons.append(f"{error.field}: {error.reason}")
        if not scope_covers(scopes, entry.required_scope):
            reasons.append(f"缺少 scope：{entry.required_scope}")
        findings.append(DryRunFinding(
            capability_id=entry.capability_id,
            ok=not reasons,
            risk_level=entry.risk_level,
            required_confirmation=required_confirmation(entry.risk_level),
            requires_dual_sign=entry.risk_level == "capital",
            reasons=reasons,
        ))
    # 传入的 upstream_calls 用于断言"dry-run 不产生真实调用"（应为 0）。
    return DryRunReport(findings=findings, upstream_calls=upstream_calls)
