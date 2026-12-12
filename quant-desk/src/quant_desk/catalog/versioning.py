"""目录版本差异与审批判定（REQ-AGT-09）。

新增写能力、风险等级上调、scope 扩大、写能力 schema 变更均需审批单号；
只读能力的新增/删除不强制审批（但仍留痕）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import CapabilityEntry
from .risk import CONFIRMATION_STRENGTH, normalize_risk_level

__all__ = ["Change", "diff_entries", "requires_approval"]


@dataclass
class Change:
    kind: str                 # added | removed | risk_raised | scope_expanded | modified
    capability_id: str
    requires_approval: bool
    detail: dict[str, Any] = field(default_factory=dict)


def _by_id(entries: list[CapabilityEntry]) -> dict[str, CapabilityEntry]:
    return {e.capability_id: e for e in entries}


def _scope_rank(scope: str) -> int:
    return CONFIRMATION_STRENGTH.get(scope, 0)


def diff_entries(old: list[CapabilityEntry],
                 new: list[CapabilityEntry]) -> list[Change]:
    """比较两个目录版本，产出变更清单。"""
    old_map = _by_id(old)
    new_map = _by_id(new)
    changes: list[Change] = []

    for cid in sorted(new_map.keys() - old_map.keys()):
        entry = new_map[cid]
        changes.append(Change(
            kind="added",
            capability_id=cid,
            requires_approval=entry.is_write(),
            detail={"risk_level": entry.risk_level, "required_scope": entry.required_scope},
        ))

    for cid in sorted(old_map.keys() - new_map.keys()):
        entry = old_map[cid]
        changes.append(Change(
            kind="removed",
            capability_id=cid,
            requires_approval=entry.is_write(),
            detail={"risk_level": entry.risk_level},
        ))

    for cid in sorted(old_map.keys() & new_map.keys()):
        before, after = old_map[cid], new_map[cid]
        old_rank = _risk_rank(before.risk_level)
        new_rank = _risk_rank(after.risk_level)
        if new_rank > old_rank:
            changes.append(Change(
                kind="risk_raised",
                capability_id=cid,
                requires_approval=True,
                detail={"before": before.risk_level, "after": after.risk_level},
            ))
        if _scope_rank(after.required_scope) > _scope_rank(before.required_scope):
            changes.append(Change(
                kind="scope_expanded",
                capability_id=cid,
                requires_approval=True,
                detail={"before": before.required_scope, "after": after.required_scope},
            ))
        if before.input_schema != after.input_schema:
            changes.append(Change(
                kind="modified",
                capability_id=cid,
                requires_approval=after.is_write(),
                detail={"field": "input_schema"},
            ))
    return changes


def _risk_rank(risk: str) -> int:
    return {"read": 0, "reversible_write": 1,
            "irreversible_write": 2, "capital": 3}[normalize_risk_level(risk)]


def requires_approval(changes: list[Change]) -> bool:
    return any(c.requires_approval for c in changes)
