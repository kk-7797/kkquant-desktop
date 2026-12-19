"""本机风控路由：TCA 交易成本分析。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ...tca import build_local_tca
from ..context import OwnerContext, get_owner_context

router = APIRouter()


def _state(request: Request, key: str) -> Any:
    from ..app import _state as impl

    return impl(request.app, key)


@router.get("/api/risk/tca")
async def risk_tca(request: Request,
                   owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    advice = _state(request, "advice")
    signals = await advice.list_signals(
        owner_scope=owner.owner_scope, owner_id=owner.owner_id)
    rows = [s.model_dump() if hasattr(s, "model_dump") else dict(s) for s in signals]
    return build_local_tca(rows)