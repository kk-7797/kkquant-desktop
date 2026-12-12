"""控制面路由装配（REQ-AGT-01～09、35、45）。

在既有 FastAPI 上 ``install_console(app)`` 即可挂载；不改动既有下单/行情路由。
缺省回环；非回环启动先 ``ConsoleConfig.validate()``，不通过直接拒绝。
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query

from ..catalog import (
    ApprovalRequired,
    CapabilityEntry,
    CatalogStore,
    CoverageReport,
    build_coverage,
    export,
    merge_routes,
    normalize_risk_level,
    validate_confirmation,
)
from ..catalog.collector import RawRoute
from .audit import AuditRecorder
from .config import ConsoleConfig

__all__ = ["build_console_router", "install_console"]


def _entry_from_dict(data: dict[str, Any]) -> CapabilityEntry:
    risk = normalize_risk_level(data.get("risk_level"))
    confirmation = validate_confirmation(risk, data.get("confirmation") or "dual_sign")
    return CapabilityEntry(
        capability_id=str(data.get("capability_id") or ""),
        semantic_name=str(data.get("semantic_name") or ""),
        source_system=str(data.get("source_system") or ""),
        route=str(data.get("route") or ""),
        method=str(data.get("method") or "GET").upper(),
        input_schema=data.get("input_schema") or {},
        output_schema=data.get("output_schema") or {},
        risk_level=risk,
        required_scope=str(data.get("required_scope") or risk),
        idempotency=str(data.get("idempotency") or "none"),
        timeout_ms=int(data.get("timeout_ms") or 15000),
        rate_limit=str(data.get("rate_limit") or ""),
        confirmation=confirmation,
        rollback_ref=data.get("rollback_ref"),
        contract_version=str(data.get("contract_version") or "v1"),
    )


def build_console_router(cfg: ConsoleConfig) -> APIRouter:
    store = CatalogStore(cfg.catalog_path)
    audit = AuditRecorder(cfg.audit_db_path)
    router = APIRouter()

    @router.get("/console/health")
    async def console_health() -> dict[str, Any]:
        current = store.current()
        return {
            "ok": True,
            "loopback": cfg.is_loopback,
            "catalog_version": current.version if current else 0,
        }

    @router.get("/catalog/coverage")
    async def catalog_coverage() -> dict[str, Any]:
        current = store.current()
        entries = current.capability_entries() if current else []
        enumerable = [
            RawRoute(source_system=e.source_system, method=e.method, route=e.route)
            for e in entries
        ]
        merged = merge_routes(enumerable)
        report: CoverageReport = build_coverage(merged.routes, entries, {}, merged.conflicts)
        return report.to_dict()

    @router.post("/catalog/publish")
    async def catalog_publish(payload: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
        raw_entries = payload.get("entries") or []
        entries = [_entry_from_dict(item) for item in raw_entries]
        try:
            published = store.publish(
                entries,
                approval_id=payload.get("approval_id"),
                note=str(payload.get("note") or ""),
            )
        except ApprovalRequired as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"version": published.version, "approval_id": published.approval_id}

    @router.post("/catalog/rollback/{version}")
    async def catalog_rollback(version: int) -> dict[str, Any]:
        try:
            rolled = store.rollback(version)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"version": rolled.version, "approval_id": rolled.approval_id}

    @router.get("/catalog/export/{kind}")
    async def catalog_export(kind: str) -> dict[str, Any]:
        current = store.current()
        if current is None:
            raise HTTPException(status_code=404, detail="能力目录尚未发布")
        try:
            tools = export(current.capability_entries(), kind)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"kind": kind.lower(), "tools": tools, "version": current.version}

    @router.get("/audit/records")
    async def audit_records(event_type: str | None = Query(default=None),
                            trace_id: str | None = Query(default=None),
                            limit: int = Query(default=100, le=500)) -> dict[str, Any]:
        return {"items": audit.search(event_type=event_type, trace_id=trace_id, limit=limit)}

    return router


def install_console(app: Any, cfg: ConsoleConfig | None = None,
                    command_service: Any | None = None) -> APIRouter:
    """校验安全配置并把控制面路由挂到既有 app。

    传入 ``command_service`` 时同时挂载 ``/console/session/command`` 会话接口。
    """
    resolved = cfg or ConsoleConfig.from_env()
    resolved.validate()
    router = build_console_router(resolved)
    app.include_router(router)
    if command_service is not None:
        from .session_api import build_session_router

        app.include_router(build_session_router(command_service, resolved))
    app.state.console_config = resolved
    return router
