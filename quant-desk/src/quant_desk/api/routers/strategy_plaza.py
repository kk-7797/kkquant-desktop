"""策略广场路由（批次 C2 第五刀：从 ``api/app.py`` 抽出）。

广场只共享策略代码，不做收益排行；发布只校验沙箱与数据契约形状，
导入才按本机能力做门禁（与原作者解耦）。

与前面几刀不同，本组没有 ``Depends`` 依赖：``_state`` 走 ``request.app``，
``_recent_quality_events`` 是 create_app 内嵌函数，通过 ``app.state`` 注入后调用。
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ...data import DataRegistry
from ...data.gate import check_manifest
from ...data.manifest import normalize_manifest
from ...strategy import check_sandbox

router = APIRouter()


def _state(app, key):
    from ..app import _state as impl

    return impl(app, key)

# --- 策略广场（方案 4.5.3）---------------------------------------------

@router.get("/api/strategy-plaza")
async def plaza_list(request: Request, source: str | None = None,
                     tag: str | None = None) -> dict[str, Any]:
    """策略广场列表。只共享代码，不做收益排行。"""
    items = _state(request.app, "plaza").list(source=source, tag=tag)
    return {"count": len(items),
            "items": [s.to_dict() for s in items]}

@router.get("/api/strategy-plaza/{plaza_id}")
async def plaza_detail(request: Request, plaza_id: str) -> dict[str, Any]:
    ps = _state(request.app, "plaza").get(plaza_id)
    if ps is None:
        raise HTTPException(404, f"广场策略 {plaza_id} 不存在")
    # 详情页顺手给出「以你本机当前能力能不能跑」：导入前就能看到缺什么，
    # 而不是点导入才吃 409。列表接口不加，避免 N 条策略各跑一次体检。
    registry: DataRegistry = _state(request.app, "data_registry")
    manifest = normalize_manifest(ps.data_requirements, params={})
    data_check = check_manifest(
        manifest, await asyncio.to_thread(registry.matrix),
        mode="backtest", enabled=True,
        quality_events=request.app.state.recent_quality_events("inconsistent"))
    return {**ps.to_dict(), "dataCheck": data_check}

@router.post("/api/strategy-plaza")
async def plaza_publish(request: Request, req: dict[str, Any]) -> dict[str, Any]:
    """发布策略到广场。

    上架只校验代码沙箱与数据契约形状，不检查发布者本机是否刚好有数据；
    订阅方导入时才按自己的数据能力做门禁。
    """
    code = str(req.get("code", ""))
    check = check_sandbox(code)
    if not check.passed:
        raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
    raw = req.get("dataRequirements", req.get("data_requirements"))
    manifest = normalize_manifest(raw, params={})
    ps = _state(request.app, "plaza").publish(
        name=str(req.get("name", "")),
        description=str(req.get("description", "")),
        code=code,
        author=str(req.get("author", "anonymous")),
        tags=req.get("tags", []),
        explanation=str(req.get("explanation", "")),
        data_requirements=manifest)
    return ps.to_dict()

@router.post("/api/strategy-plaza/{plaza_id}/import")
async def plaza_import(request: Request, plaza_id: str) -> dict[str, Any]:
    """导入广场策略到"我的策略"（复制，与原作者解耦）。

    导入时重新跑沙箱校验，并按本机能力矩阵做数据门禁；manifest 缺失的
    老条目按 bar.daily 推断，不因升级而无法导入。
    """
    from ...strategy import StrategyCreate
    ps = _state(request.app, "plaza").get(plaza_id)
    if ps is None:
        raise HTTPException(404, f"广场策略 {plaza_id} 不存在")
    check = check_sandbox(ps.code)
    if not check.passed:
        raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
    manifest = normalize_manifest(ps.data_requirements, params={})
    registry: DataRegistry = _state(request.app, "data_registry")
    data_check = check_manifest(
        manifest, await asyncio.to_thread(registry.matrix),
        mode="backtest", enabled=True,
        quality_events=request.app.state.recent_quality_events("inconsistent"))
    if data_check.get("blocked"):
        raise HTTPException(409, detail={
            "code": "DATA_GATE_BLOCKED",
            "message": data_check.get("summary")
            or "本机缺少该策略必需的数据能力",
            "dataCheck": data_check,
        })
    strategy = await _state(request.app, "strategy").create(StrategyCreate(
        name=f"{ps.name}（导入）", description=ps.description,
        code=ps.code, explanation=ps.explanation,
        tags=ps.tags + ["imported"], source="web",
        data_requirements=manifest))
    _state(request.app, "plaza").increment_download(plaza_id)
    return {"plaza_id": plaza_id, "strategy_id": strategy.id,
            "sandbox": check.model_dump(), "dataCheck": data_check}

