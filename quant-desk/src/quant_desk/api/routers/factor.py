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
    cross_section_report,
    cross_sectional_ic,
    factor_compare,
    factor_report,
    ic_analysis,
    layered_backtest,
    rolling_oos,
)
from ..schemas_factor import CrossSectionRequest, FactorCompareRequest, FactorRequest

router = APIRouter()


async def _klines(app, req: FactorRequest | FactorCompareRequest) -> list[dict[str, Any]]:
    from ..app import _strict_backtest_klines

    try:
        return await _strict_backtest_klines(
            app, req.market, req.code, req.count,
            interval=req.interval, adjust=req.adjust)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


async def _universe_klines(app, req: CrossSectionRequest
                           ) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, str]]]:
    """逐标的取数；取不到的标的记录到 failures，**不静默丢弃**（失败显性）。

    全部标的都取不到 → 503（行情不可用）；部分失败 → 返回成功部分 + failures，
    由调用方决定是否继续（横截面本身也会因标的不足显性报 error）。
    """
    from ..app import _strict_backtest_klines

    bars: dict[str, list[dict[str, Any]]] = {}
    failures: list[dict[str, str]] = []
    unavailable = 0
    for code in req.codes:
        try:
            rows = await _strict_backtest_klines(
                app, req.market, code, req.count,
                interval=req.interval, adjust=req.adjust)
        except MarketUnavailable as exc:
            unavailable += 1
            failures.append({"code": code, "reason": str(exc)})
            continue
        except ValueError as exc:
            failures.append({"code": code, "reason": str(exc)})
            continue
        if not rows:
            failures.append({"code": code, "reason": "行情源未返回 K 线"})
        else:
            bars[code] = rows
    if unavailable == len(req.codes):
        raise HTTPException(503, "所有标的行情均不可用")
    return bars, failures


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


@router.post("/api/factor/compare")
async def factor_compare_endpoint(request: Request,
                                  req: FactorCompareRequest) -> dict[str, Any]:
    """同一标的横评多个因子：IC/分层/滚动 OOS 摘要，按输入顺序返回，不排序不标最优。

    单个因子未知或算不出来只在该行带 ``errors``，不影响其他因子；HTTP 仍 200。
    """
    klines = await _klines(request.app, req)
    if not klines:
        raise HTTPException(404, "行情源未返回 K 线数据")
    return await asyncio.to_thread(
        factor_compare, klines, req.factors or None, horizon=req.horizon,
        layers=req.layers, oos_window=req.oos_window, oos_step=req.oos_step,
        params=req.params)


@router.post("/api/factor/report")
async def factor_full_report(request: Request, req: FactorRequest) -> dict[str, Any]:
    """一页式报告：IC + 分层 + 滚动 OOS 合并，任一项失败只在自己那项带 error。"""
    klines = await _klines(request.app, req)
    if not klines:
        raise HTTPException(404, "行情源未返回 K 线数据")
    return await asyncio.to_thread(
        factor_report, klines, req.factor, horizon=req.horizon, layers=req.layers,
        oos_window=req.oos_window, oos_step=req.oos_step, params=req.params)


# --- 多标的横截面（P3 深化）-------------------------------------------------

@router.post("/api/factor/cross-section/ic")
async def factor_cross_section_ic(request: Request, req: CrossSectionRequest) -> dict[str, Any]:
    bars, failures = await _universe_klines(request.app, req)
    result = await asyncio.to_thread(
        cross_sectional_ic, bars, req.factor, horizon=req.horizon, params=req.params)
    result["requestedCodes"] = len(req.codes)
    result["availableCodes"] = len(bars)
    result["failures"] = failures  # 取数失败的标的显式列出，不静默
    return result


@router.post("/api/factor/cross-section/report")
async def factor_cross_section_report(request: Request, req: CrossSectionRequest) -> dict[str, Any]:
    """横截面一页式报告：IC + 分层；各自独立带 error。"""
    bars, failures = await _universe_klines(request.app, req)
    result = await asyncio.to_thread(
        cross_section_report, bars, req.factor, horizon=req.horizon,
        layers=req.layers, params=req.params)
    result["requestedCodes"] = len(req.codes)
    result["availableCodes"] = len(bars)
    result["failures"] = failures
    return result
