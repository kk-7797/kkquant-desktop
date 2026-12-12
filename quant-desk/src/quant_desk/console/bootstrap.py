"""能力目录引导（T-AGT-004/005）：``RawRoute`` → ``CapabilityEntry`` → 发布。

补齐"采集到原始路由后如何落到 12 字段能力条目"的缺口：
- 风险等级缺省一律 ``capital``（fail-closed），可按 ``capability_id`` 覆盖；
- 确认强度由风险推导，不得降低；
- 写操作幂等缺省 ``required``；
- 发布仍需审批单号（写类变更），复用 ``CatalogStore``。
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from ..catalog.collector import RawRoute
from ..catalog.models import CapabilityEntry
from ..catalog.risk import normalize_risk_level, required_confirmation
from ..catalog.store import CatalogStore, CatalogVersion

__all__ = ["capability_id_for", "entry_from_raw", "entries_from_routes",
           "bootstrap_catalog"]


def _slug(route: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", route).strip("_").lower()
    return cleaned or "root"


def capability_id_for(route: RawRoute) -> str:
    return f"{route.source_system}.{route.method.lower()}.{_slug(route.route)}"


def entry_from_raw(route: RawRoute, risk_level: str | None = None) -> CapabilityEntry:
    risk = normalize_risk_level(risk_level or route.risk_level)
    return CapabilityEntry(
        capability_id=capability_id_for(route),
        semantic_name=route.semantic_name or f"{route.method} {route.route}",
        source_system=route.source_system,
        route=route.route,
        method=route.method,
        input_schema=route.input_schema or {},
        output_schema=route.output_schema or {},
        risk_level=risk,
        required_scope=route.required_scope or risk,
        idempotency=route.idempotency or ("required" if risk != "read" else "none"),
        timeout_ms=15000,
        rate_limit="",
        confirmation=required_confirmation(risk),
        rollback_ref=None,
        contract_version=route.contract_version,
    )


def entries_from_routes(routes: Sequence[RawRoute],
                        risk_overrides: Mapping[str, str] | None = None) -> list[CapabilityEntry]:
    overrides = dict(risk_overrides or {})
    return [entry_from_raw(route, overrides.get(capability_id_for(route))) for route in routes]


def bootstrap_catalog(store: CatalogStore, routes: Sequence[RawRoute],
                      risk_overrides: Mapping[str, str] | None = None,
                      approval_id: str | None = None,
                      note: str = "") -> CatalogVersion:
    entries = entries_from_routes(routes, risk_overrides)
    return store.publish(entries, approval_id=approval_id, note=note)
