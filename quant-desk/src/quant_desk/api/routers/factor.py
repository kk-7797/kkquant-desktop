"""因子研究路由（P2）：IC/IR、分层回测、滚动样本外。

计算走 ``factor`` 纯函数（无 I/O、不撮合、不落库），用 ``to_thread`` 避免长计算
堵住事件循环——与回测句柄同一打法。取数统一走 ``_strict_backtest_klines``，
"行情不可用 → 503 / 无 K 线 → 404" 三级语义与回测端点一致。

因子报告里的每项可独立带 ``error``（样本不足/参数非法），HTTP 仍返回 200——
「失败显性」由响应体的 error 字段承担，不靠 HTTP 状态码一刀切清空整份报告。
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ...clients import MarketUnavailable
from ...factor import (
    factor_report, ic_analysis, layered_backtest, rolling_oos,
)
from ..schemas_factor import FactorRequest

router = APIRouter()


async def _klines(app, req: FactorRequest) -> list[dict[str, Any]]:
    from ..app import _strict_backtest_klines

    try:
        return await _strict_backtest_klines(
            app, req.market, req.code, req.count,
            interval=req.interval, adjust=req.adjust)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/api/factor/factors")
async def factor_factors() -> dict[str, Any]:
    """内置因子清单 + 参数说明（前端下拉用，不在客户端写死）。"""
    from ...factor import FACTORS

    return {"factors": [
        {
            "name": spec.name,
            "label": spec.label,
            "description": spec.description,
            "default_params": spec.default_params,
            "min_bars": spec.min_bars,
        }
        for spec in FACTORS.values()
    ]}


@router.post("/api/factor/ic")
async def factor_ic(request: Request, req: FactorRequest) -> dict[str, Any]:
    klines = await _klines(request.app, req)
    if not klines:
        raise HTTPException(404, "行情源未返回 K 线数据")
    return await asyncio.to_thread(
        ic_analysis, klines, req.factor, horizon=req.horizon, params=req.params)


@router.post("/api/factor/layered")
async def factor_layered(request: Request, req: FactorRequest) -> dict[str, Any]:
    klines = await _klines(request.app, req)
    if not klines:
        raise HTTPException(404, "行情源未返回 K 线数据")
    return await asyncio.to_thread(
        layered_backtest, klines, req.factor, horizon=req.horizon,
        layers=req.layers, params=req.params)


@router.post("/api/factor/oos")
async def factor_oos(request: Request, req: FactorRequest) -> dict[str, Any]:
    klines = await _klines(request.app, req)
    if not klines:
        raise HTTPException(404, "行情源未返回 K 线数据")
    return await asyncio.to_thread(
        rolling_oos, klines, req.factor, horizon=req.horizon,
        window=req.oos_window, step=req.oos_step, params=req.params)


@router.post("/api/factor/report")
async def factor_full_report(request: Request, req: FactorRequest) -> dict[str, Any]:
    """一页式报告：IC + 分层 + 滚动 OOS 合并，任一项失败只在自己那项带 error。"""
    klines = await _klines(request.app, req)
    if not klines:
        raise HTTPException(404, "行情源未返回 K 线数据")
    return await asyncio.to_thread(
        factor_report, klines, req.factor, horizon=req.horizon, layers=req.layers,
        oos_window=req.oos_window, oos_step=req.oos_step, params=req.params)

