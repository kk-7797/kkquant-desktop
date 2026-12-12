"""多来源合并与冲突裁决（REQ-AGT-05）。

去重键为 ``(source_system, method, route)``。当同一键出现在多个来源且 schema /
风险等级不一致时，以"运行期实际路由"（OpenAPI / controller）优先，``tauri`` /
``agent_tools`` 契约退让，并写入差异报告。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .collector import RawRoute

__all__ = ["Conflict", "MergeResult", "merge_routes"]

# 优先级越高越接近"运行期真相"。
_ORIGIN_PRIORITY: dict[str, int] = {
    "openapi": 30,
    "controller": 30,
    "tauri": 20,
    "agent_tools": 10,
}


@dataclass
class Conflict:
    key: tuple[str, str, str]
    origins: list[str]
    resolution: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class MergeResult:
    routes: list[RawRoute] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    duplicates_removed: int = 0


def _schema_fingerprint(route: RawRoute) -> str:
    import json

    return json.dumps({
        "input": route.input_schema,
        "output": route.output_schema,
        "risk": route.risk_level,
    }, sort_keys=True, ensure_ascii=False)


def merge_routes(routes: list[RawRoute]) -> MergeResult:
    """合并去重并按"运行期优先"裁决冲突。"""
    grouped: dict[tuple[str, str, str], list[RawRoute]] = {}
    for route in routes:
        grouped.setdefault(route.key, []).append(route)

    merged: list[RawRoute] = []
    conflicts: list[Conflict] = []
    duplicates = 0
    for key, items in grouped.items():
        if len(items) == 1:
            merged.append(items[0])
            continue
        duplicates += len(items) - 1
        items_sorted = sorted(
            items, key=lambda r: _ORIGIN_PRIORITY.get(r.origin, 0), reverse=True)
        winner = items_sorted[0]
        fingerprints = {_schema_fingerprint(r) for r in items}
        if len(fingerprints) > 1:
            conflicts.append(Conflict(
                key=key,
                origins=[r.origin for r in items_sorted],
                resolution=f"runtime_preferred:{winner.origin}",
                detail={
                    "winner": winner.origin,
                    "disagreeing": [r.origin for r in items_sorted[1:]],
                },
            ))
        merged.append(winner)

    merged.sort(key=lambda r: (r.source_system, r.route, r.method))
    return MergeResult(routes=merged, conflicts=conflicts,
                       duplicates_removed=duplicates)
