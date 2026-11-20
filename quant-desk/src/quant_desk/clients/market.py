"""行情聚合层：FQGate 直连优先，失败时走受控端 market.quote/klines 兜底。

为什么需要兜底
--------------
README 写「FQGate 直连 + 兜底」——FQGate 是本机闭源网关，可能未安装、到期
（正式版 30 天有效期）或崩溃。此时若 guling-trader 受控端在线，其内置的
``fqgate_proxy`` 能转发行情，作为降级路径保证行情不中断。

两条路径返回格式可能略有差异（FQGate 原生 vs 受控端 contract v2 信封的 data），
本层统一成与 FQGate 一致的返回类型，并附带 ``source`` 标识来源供前端展示。
"""
from __future__ import annotations

import logging
from typing import Any

from ..relay.hub import TraderOffline, TraderTimeout
from .fqgate import FQGateClient, FQGateUnavailable
from .trader import TraderClient

logger = logging.getLogger(__name__)

__all__ = ["MarketService", "MarketUnavailable"]


class MarketUnavailable(RuntimeError):
    """FQGate 与受控端均不可用，行情彻底中断。"""


class MarketService:
    """行情聚合：FQGate → 受控端兜底。

    用法::

        source, data = await market.quote(["USHA600000"])
        source, rows = await market.klines("USHA", "600000", count=100)
    """

    def __init__(self, fqgate: FQGateClient, trader: TraderClient) -> None:
        self.fqgate = fqgate
        self.trader = trader

    async def quote(self, securities: list[str],
                    market_group: str = "cn") -> tuple[str, dict[str, Any]]:
        """实时快照。返回 (source, data)。source ∈ {"fqgate", "trader_fallback"}。"""
        try:
            return "fqgate", await self.fqgate.quote(securities, market_group)
        except FQGateUnavailable as fqgate_err:
            logger.warning("FQGate 不可用，走受控端行情兜底：%s", fqgate_err)
            try:
                result = await self.trader.market_quote(securities, market_group)
            except TraderOffline:
                raise MarketUnavailable(
                    f"FQGate 与受控端均不可用：{fqgate_err}") from fqgate_err
            except TraderTimeout as exc:
                raise MarketUnavailable(
                    f"FQGate 不可用且受控端行情超时：{exc}") from exc
            if not result.ok:
                raise MarketUnavailable(
                    f"FQGate 不可用且受控端行情失败：{result.message}") from fqgate_err
            data = result.data if isinstance(result.data, dict) else {"data": result.data}
            return "trader_fallback", data

    async def klines(self, market: str, code: str, **kw: Any) -> tuple[str, list[dict[str, Any]]]:
        """历史 K 线。返回 (source, rows)。"""
        try:
            return "fqgate", await self.fqgate.klines(market, code, **kw)
        except FQGateUnavailable as fqgate_err:
            logger.warning("FQGate 不可用，走受控端 K 线兜底：%s", fqgate_err)
            try:
                result = await self.trader.market_klines(market, code, **kw)
            except TraderOffline:
                raise MarketUnavailable(
                    f"FQGate 与受控端均不可用：{fqgate_err}") from fqgate_err
            except TraderTimeout as exc:
                raise MarketUnavailable(
                    f"FQGate 不可用且受控端 K 线超时：{exc}") from exc
            if not result.ok:
                raise MarketUnavailable(
                    f"FQGate 不可用且受控端 K 线失败：{result.message}") from fqgate_err
            rows = _normalize_klines_data(result.data)
            return "trader_fallback", rows

    # --- FQGate 直连行情（无受控端兜底） -------------------------------------
    # 以下能力受控端不转发，仅 FQGate 直连；失败统一抛 MarketUnavailable。

    async def _direct(self, coro: Any, label: str) -> tuple[str, Any]:
        try:
            return "fqgate", await coro
        except FQGateUnavailable as exc:
            raise MarketUnavailable(f"FQGate {label} 不可用：{exc}") from exc

    async def trading_status(self, market: str, code: str) -> tuple[str, Any]:
        """交易状态。返回 (source, data)。"""
        return await self._direct(self.fqgate.trading_status(market, code),
                                  "trading_status")

    async def depth(self, securities: list[dict[str, str]] | list[str]) -> tuple[str, Any]:
        """五档盘口。返回 (source, data)。"""
        return await self._direct(self.fqgate.depth(securities), "depth")

    async def tick(self, market: str, code: str) -> tuple[str, Any]:
        """成交明细。返回 (source, data)。"""
        return await self._direct(self.fqgate.tick(market, code), "tick")

    async def corporate_action(self, market: str, code: str) -> tuple[str, Any]:
        """除权除息。返回 (source, data)。"""
        return await self._direct(self.fqgate.corporate_action(market, code),
                                  "corporate_action")

    async def intraday(self, market: str, code: str) -> tuple[str, Any]:
        """当日分时。返回 (source, data)。"""
        return await self._direct(self.fqgate.intraday(market, code), "intraday")


def _normalize_klines_data(data: Any) -> list[dict[str, Any]]:
    """把受控端返回的 K 线数据归一化成 list[dict]，与 FQGate 口径一致。"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("klines", "data", "items", "result", "rows"):
            value = data.get(key)
            if isinstance(value, list):
                return value
        return [data]
    return []
