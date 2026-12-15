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

from .cost_compare import compare_cost_drag
from .engine import (
    STRATEGIES,
    detect_overfitting,
    run_backtest,
    run_backtest_with_factory,
    run_cross_section_backtest,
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
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            run_param_sweep, klines, strategy=strategy, cash=cash,
            commission=commission, param_grid=param_grid)

    async def cost_drag(
        self,
        klines: list[dict[str, Any]],
        *,
        strategy: str = "sma_cross",
        cash: float = 1_000_000.0,
        commission: float = 0.0003,
        **params: Any,
    ) -> dict[str, Any]:
        """同一套信号把佣金归零重跑一次：佣金吃掉多少收益。"""
        return await asyncio.to_thread(
            compare_cost_drag, klines, strategy=strategy, cash=cash,
            commission=commission, **params)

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

    async def run_code(
        self,
        klines: list[dict[str, Any]],
        code: str,
        *,
        strategy_name: str = "custom",
        cash: float = 1_000_000.0,
        commission: float = 0.0003,
        **params: Any,
    ) -> dict[str, Any]:
        """用户 / AI 生成的策略代码回测。

        代码在**内核**加载执行，与实盘运行（``RunManager`` 同样用
        ``make_strategy_factory``）是同一条路径：内核本来就是策略代码的执行方，
        客户端只送源码与参数，不引入新的信任边界。
        """
        from ..strategy.loader import make_strategy_factory

        factory = make_strategy_factory(code)
        return await asyncio.to_thread(
            run_backtest_with_factory, klines, factory,
            strategy_name=strategy_name, cash=cash, commission=commission, **params)

    async def cross_section(
        self,
        frames: dict[str, list[dict[str, Any]]],
        code: str,
        *,
        strategy_name: str = "custom",
        cash: float = 1_000_000.0,
        commission: float = 0.0003,
        **params: Any,
    ) -> dict[str, Any]:
        """横截面回测：多标的日线 + 策略代码，同样在内核加载与执行。"""
        from ..strategy.loader import make_strategy_factory

        factory = make_strategy_factory(code)
        return await asyncio.to_thread(
            run_cross_section_backtest, frames, factory,
            strategy_name=strategy_name, cash=cash, commission=commission, **params)
