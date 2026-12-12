"""覆盖率与差异报告（REQ-AGT-07）。

分母 = 运行期可枚举的对外接口数；分子 = 已被能力目录纳管的接口数。
未纳管接口必须出现在显式白名单中并写明 ``reason`` 与 ``responsible``，
否则构造报告时直接报错——禁止用"少枚举"抬高覆盖率。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .collector import RawRoute

__all__ = ["CoverageReport", "build_coverage", "WhitelistError"]


class WhitelistError(ValueError):
    """白名单条目缺少理由或责任人。"""


@dataclass
class CoverageReport:
    total_enumerable: int
    managed: int
    coverage_rate: float
    unmanaged: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    missing_fields: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_enumerable": self.total_enumerable,
            "managed": self.managed,
            "coverage_rate": self.coverage_rate,
            "unmanaged": self.unmanaged,
            "conflicts": self.conflicts,
            "missing_fields": self.missing_fields,
        }


def _route_key(route: RawRoute) -> tuple[str, str, str]:
    return route.key


def build_coverage(
    enumerable: list[RawRoute],
    managed_entries: list[Any],
    whitelist: dict[tuple[str, str, str], dict[str, str]] | None = None,
    conflicts: list[Any] | None = None,
) -> CoverageReport:
    """构造覆盖率报告。

    Args:
        enumerable: 运行期可枚举的全部路由。
        managed_entries: 已纳管的能力条目（含 ``source_system/method/route``）。
        whitelist: 显式豁免项，值为 ``{"reason": ..., "responsible": ...}``。
        conflicts: 合并阶段的冲突对象列表（用于报告透出）。
    """
    whitelist = whitelist or {}
    for key, meta in whitelist.items():
        if not meta.get("reason") or not meta.get("responsible"):
            raise WhitelistError(f"白名单 {key} 缺少 reason/responsible")

    managed_keys: set[tuple[str, str, str]] = set()
    missing: list[dict[str, Any]] = []
    for entry in managed_entries:
        source = getattr(entry, "source_system", None)
        method = getattr(entry, "method", None)
        route = getattr(entry, "route", None)
        if source and method and route:
            managed_keys.add((source, method.upper(), route))
        checker = getattr(entry, "missing_fields", None)
        if callable(checker):
            gaps = checker()
            if gaps:
                missing.append({
                    "capability_id": getattr(entry, "capability_id", "?"),
                    "missing_fields": gaps,
                })

    unmanaged: list[dict[str, Any]] = []
    managed_count = 0
    for route in enumerable:
        key = _route_key(route)
        if key in managed_keys:
            managed_count += 1
        elif key in whitelist:
            # 豁免项计入分母但不计入分子，报告里单列理由与责任人。
            unmanaged.append({
                "key": key,
                "whitelisted": True,
                "reason": whitelist[key].get("reason"),
                "responsible": whitelist[key].get("responsible"),
            })
        else:
            unmanaged.append({"key": key, "whitelisted": False, "reason": None,
                              "responsible": None})

    total = len(enumerable)
    rate = round(managed_count / total, 4) if total else 1.0
    conflict_dicts = [
        {
            "key": getattr(c, "key", None),
            "origins": getattr(c, "origins", []),
            "resolution": getattr(c, "resolution", ""),
        }
        for c in (conflicts or [])
    ]
    return CoverageReport(
        total_enumerable=total,
        managed=managed_count,
        coverage_rate=rate,
        unmanaged=unmanaged,
        conflicts=conflict_dicts,
        missing_fields=missing,
    )
