"""回测路由（批次 C2 第四刀：从 ``api/app.py`` 抽出）。

范围：策略清单、单标的回测、组合回测、过拟合检测、参数扫描。
行情取数统一走 ``_strict_backtest_klines``（延迟委托 app 实现），
"行情不可用 → 503 / 无 K 线 → 404 / 回测后端缺失 → 501" 三级语义原样保留。

计算侧已句柄化（S3 / B4）：撮合与绩效在 kkcore，本层只取数与拼 HTTP 语义。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ...clients import MarketUnavailable
from ...core import BacktestUnavailable
from ..schemas_backtest import BacktestRequest, PortfolioBacktestRequest

router = APIRouter()


async def _strict_backtest_klines(app, *args, **kwargs):
    """延迟委托 ``api.app._strict_backtest_klines``：回测取数与行情兜底只留一处实现。"""
    from ..app import _strict_backtest_klines as impl

    return await impl(app, *args, **kwargs)

# --- 回测 ---------------------------------------------------------------

@router.get("/api/backtest/strategies")
async def backtest_strategies(request: Request) -> dict[str, Any]:
    return {"strategies": await request.app.state.backtest.strategies()}

@router.post("/api/backtest")
async def backtest(request: Request, req: BacktestRequest) -> dict[str, Any]:
    backtests = request.app.state.backtest
    strategies = await backtests.strategies()
    if req.strategy not in strategies:
        raise HTTPException(400, f"未知策略，可选：{strategies}")
    try:
        klines = await _strict_backtest_klines(
            request.app, req.market, req.code, req.count,
            interval=req.interval, adjust=req.adjust)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not klines:
        raise HTTPException(404, "行情源未返回 K 线数据")
    try:
        return await backtests.run(
            klines, strategy=req.strategy, cash=req.cash,
            commission=req.commission, **req.params)
    except BacktestUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@router.post("/api/backtest/portfolio")
async def backtest_portfolio(request: Request, req: PortfolioBacktestRequest) -> dict[str, Any]:
    """组合级回测：多标的，输出组合净值、相关性、资金分配。"""
    backtests = request.app.state.backtest
    strategies = await backtests.strategies()
    if req.strategy not in strategies:
        raise HTTPException(400, f"未知策略，可选：{strategies}")
    klines_by_symbol: dict[str, list] = {}
    weights: dict[str, float] = {}
    for sym in req.symbols:
        key = f"{sym.market}{sym.code}"
        try:
            rows = await _strict_backtest_klines(
                request.app, sym.market, sym.code, req.count,
                interval=req.interval, adjust=req.adjust)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if not rows:
            raise HTTPException(404, f"{key} 未返回 K 线数据")
        klines_by_symbol[key] = rows
        weights[key] = sym.weight
    try:
        return await backtests.portfolio(
            klines_by_symbol, weights, strategy=req.strategy, cash=req.cash,
            commission=req.commission, **req.params)
    except BacktestUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@router.post("/api/backtest/overfit")
async def backtest_overfit(request: Request, req: BacktestRequest) -> dict[str, Any]:
    """过拟合检测：样本内/样本外分割。"""
    backtests = request.app.state.backtest
    try:
        klines = await _strict_backtest_klines(
            request.app, req.market, req.code, req.count,
            interval=req.interval, adjust=req.adjust)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    try:
        return await backtests.overfit(
            klines, strategy=req.strategy, cash=req.cash,
            commission=req.commission, **req.params)
    except BacktestUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc

@router.post("/api/backtest/cost-drag")
async def backtest_cost_drag(request: Request, req: BacktestRequest) -> dict[str, Any]:
    """佣金吃掉多少：同一套信号把佣金归零重跑一次（印花税/滑点是估算、不进净值，单列）。"""
    backtests = request.app.state.backtest
    try:
        klines = await _strict_backtest_klines(
            request.app, req.market, req.code, req.count,
            interval=req.interval, adjust=req.adjust)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    try:
        return await backtests.cost_drag(
            klines, strategy=req.strategy, cash=req.cash,
            commission=req.commission, **req.params)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except BacktestUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc


@router.post("/api/backtest/sweep")
async def backtest_sweep(request: Request, req: BacktestRequest) -> dict[str, Any]:
    """参数扫描：把整张网格跑一遍，回整张网格 + 分布概括（不排序、不标最优）。"""
    backtests = request.app.state.backtest
    try:
        klines = await _strict_backtest_klines(
            request.app, req.market, req.code, req.count,
            interval=req.interval, adjust=req.adjust)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    grid = req.params.get("grid") if req.params else None
    try:
        payload = await backtests.sweep(
            klines, strategy=req.strategy, cash=req.cash,
            commission=req.commission, param_grid=grid)
        return {"count": int(payload.get("summary", {}).get("cells", 0)), **payload}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except BacktestUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc
