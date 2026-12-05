"""回测引擎的内核句柄（S3 / B4）：内置策略的撮合与绩效计算。

客户端只负责取数：K 线拉好后送进来，内核跑 backtrader 并把结果回传。
自定义策略工厂（``run_backtest_with_factory`` / ``run_cross_section_backtest``）
仍留在客户端——factory 是执行用户策略代码的闭包，不能 JSON 化，二期再决策。

backtrader 是重计算：句柄方法统一 ``to_thread``，避免一次参数扫描把内核事件循环
堵住几十秒。
"""
from __future__ import annotations

import asyncio
from typing import Any

from .engine import (
    STRATEGIES,
    detect_overfitting,
    run_backtest,
    run_param_sweep,
    run_portfolio_backtest,
)

__all__ = ["BacktestService"]


class BacktestService:
    async def strategies(self) -> list[str]:
        """内置策略清单：客户端用它做入参校验与下拉，不在发布物里写死。"""
        return list(STRATEGIES)

    async def run(
        self,
        klines: list[dict[str, Any]],
        *,
        strategy: str = "sma_cross",
        cash: float = 1_000_000.0,
        commission: float = 0.0003,
        **params: Any,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            run_backtest, klines, strategy=strategy, cash=cash,
            commission=commission, **params)

    async def portfolio(
        self,
        klines_by_symbol: dict[str, list[dict[str, Any]]],
        weights: dict[str, float],
        *,
        strategy: str = "sma_cross",
        cash: float = 1_000_000.0,
        commission: float = 0.0003,
        **params: Any,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            run_portfolio_backtest, klines_by_symbol, weights, strategy=strategy,
            cash=cash, commission=commission, **params)

    async def sweep(
        self,
        klines: list[dict[str, Any]],
        *,
        strategy: str = "sma_cross",
        cash: float = 1_000_000.0,
        commission: float = 0.0003,
        param_grid: dict[str, list[Any]] | None = None,
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(
            run_param_sweep, klines, strategy=strategy, cash=cash,
            commission=commission, param_grid=param_grid)

    async def overfit(
        self,
        klines: list[dict[str, Any]],
        *,
        strategy: str = "sma_cross",
        cash: float = 1_000_000.0,
        commission: float = 0.0003,
        split_ratio: float = 0.7,
        **params: Any,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            detect_overfitting, klines, strategy=strategy, cash=cash,
            commission=commission, split_ratio=split_ratio, **params)
