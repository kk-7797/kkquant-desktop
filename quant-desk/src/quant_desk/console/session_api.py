"""会话命令 / 确认 / 回滚 HTTP 接口（REQ-AGT-10、14、15）。

异常映射：
- ``SCOPE_REQUIRED → 403``
- ``NEEDS_CLARIFICATION → 200 + clarify``
- ``UPSTREAM_CONTRACT_MISMATCH → 409``
- ``CONFIRMATION_EXPIRED → 410``
- ``CONFIRMATION_PARAM_CHANGED → 409``
- ``DUAL_SIGN_PENDING → 202``（M3 接入）
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request

from .auth import IdentityResolver, ScopeRequired
from .config import ConsoleConfig
from .confirmation.service import (
    ConfirmationService,
    ConfirmExpired,
    ConfirmNotPending,
    ConfirmParamChanged,
)
from .rollback.executor import RollbackExecutor
from .rollback.models import RollbackPlan, RollbackStep
from .session_models import CommandRequest, SessionError
from .session_service import CommandService

__all__ = ["build_session_router"]

_ERROR_STATUS = {
    "UPSTREAM_CONTRACT_MISMATCH": 409,
    "SCOPE_REQUIRED": 403,
    "CONFIRMATION_EXPIRED": 410,
    "CONFIRMATION_PARAM_CHANGED": 409,
    "CONFIRMATION_NOT_PENDING": 409,
    "DUAL_SIGN_PENDING": 202,
}


def build_session_router(service: CommandService,
                         config: ConsoleConfig | None = None,
                         *,
                         confirmations: ConfirmationService | None = None,
                         rollback_executor: RollbackExecutor | None = None) -> APIRouter:
    cfg = config or ConsoleConfig()
    resolver = IdentityResolver(token=cfg.token)
    router = APIRouter()

    @router.post("/console/session/command")
    async def session_command(request: Request,
                              payload: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
        identity = resolver.resolve(request.headers, is_loopback=cfg.is_loopback)
        command = CommandRequest(
            session_id=str(payload.get("session_id") or ""),
            raw_text=str(payload.get("raw_text") or ""),
            tenant=str(payload.get("tenant") or identity.tenant),
            user=str(payload.get("user") or identity.user),
            channel=str(payload.get("channel") or "text"),
            device_id=payload.get("device_id"),
            transcript_confidence=payload.get("transcript_confidence"),
            idempotency_key=payload.get("idempotency_key"),
            args=payload.get("args"),
        )
        try:
            result = await service.handle(command, identity)
        except ScopeRequired as exc:
            raise HTTPException(status_code=403,
                                detail={"code": "SCOPE_REQUIRED",
                                        "required": exc.required}) from exc
        except SessionError as exc:
            status = _ERROR_STATUS.get(exc.code, 502)
            raise HTTPException(status_code=status,
                                detail={"code": exc.code, "message": exc.message}) from exc
        return result.to_dict()

    @router.post("/console/session/confirm")
    async def session_confirm(payload: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
        if confirmations is None:
            raise HTTPException(status_code=400, detail="确认服务未启用")
        confirmation_id = str(payload.get("confirmation_id") or "")
        confirmer = str(payload.get("confirmer") or "anonymous")
        current_args_hash = payload.get("current_args_hash")
        try:
            if str(payload.get("decision") or "approve") == "reject":
                item = confirmations.reject(confirmation_id, confirmer)
            else:
                item = confirmations.approve(confirmation_id, confirmer, current_args_hash)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConfirmExpired as exc:
            raise HTTPException(status_code=410,
                                detail={"code": "CONFIRMATION_EXPIRED",
                                        "message": str(exc)}) from exc
        except ConfirmParamChanged as exc:
            raise HTTPException(status_code=409,
                                detail={"code": "CONFIRMATION_PARAM_CHANGED",
                                        "message": str(exc)}) from exc
        except ConfirmNotPending as exc:
            raise HTTPException(status_code=409,
                                detail={"code": "CONFIRMATION_NOT_PENDING",
                                        "message": str(exc)}) from exc
        return item.to_dict()

    @router.post("/console/session/rollback")
    async def session_rollback(payload: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
        if rollback_executor is None:
            raise HTTPException(status_code=400, detail="回滚执行器未启用")
        steps = [
            RollbackStep(
                step_no=int(raw.get("step_no") or 0),
                compensation_capability_id=str(raw.get("compensation_capability_id") or ""),
                args=raw.get("args") or {},
                idempotency_key=str(raw.get("idempotency_key") or ""),
                expected=str(raw.get("expected") or ""),
            )
            for raw in (payload.get("steps") or [])
        ]
        plan = RollbackPlan(
            command_id=str(payload.get("command_id") or ""),
            reversibility=str(payload.get("reversibility") or "reversible"),
            steps=steps,
        )
        result = await rollback_executor.execute(plan)
        return result.to_dict()

    return router
