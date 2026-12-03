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

import asyncio
import logging
import re
import time
from collections.abc import Iterable
from typing import Any

from ..relay.hub import TraderOffline, TraderTimeout
from .fqgate import FQGateClient, FQGateUnavailable
from .trader import TraderClient

logger = logging.getLogger(__name__)

__all__ = ["MarketService", "MarketUnavailable"]

# 行情不可用的短期记忆（2026-11-28 深度测试实测）：FQGate 没启动时，一次行情调用
# 要先撞一次连接失败，再等受控端回一个「方法 'market.quote' 不支持」——两个风控接口
# （/api/risk/overview、/api/risk/control）因此各自稳定 2 秒，每刷一次页面都重付一次。
# 失败点记进来，TTL 内直接判不可用。
# 2026-11-28 追加定位：那 2 秒其实全花在「连 17281」上（本机防火墙对回环未监听端口丢 SYN，
# 原始 socket 也要 2030ms 才 refused）。FQGate 客户端已把 connect 预算压到 0.5s，这里再把
# 记忆期拉长到 60s：没装 FQGate 时最多每分钟左右付 0.5s，不再每刷一次页面付 2s。
_FQGATE_DOWN_TTL = 60.0
_TRADER_DOWN_TTL = 30.0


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
        # 失败缓存：见模块顶部 _FQGATE_DOWN_TTL 注释
        self._fqgate_down_until = 0.0
        self._fqgate_last_error = ""
        self._trader_down_until = 0.0
        self._trader_down_reason = ""

    def _fqgate_usable(self) -> bool:
        return time.monotonic() >= self._fqgate_down_until

    def _mark_recovered(self) -> None:
        self._fqgate_down_until = 0.0
        self._fqgate_last_error = ""
        self._trader_down_until = 0.0
        self._trader_down_reason = ""

    def _mark_trader_down(self, reason: str) -> None:
        self._trader_down_until = time.monotonic() + _TRADER_DOWN_TTL
        self._trader_down_reason = reason

    async def quote(self, securities: list[str],
                    market_group: str = "cn") -> tuple[str, dict[str, Any]]:
        """实时快照。返回 (source, data)。source ∈ {"fqgate", "trader_fallback"}。"""
        fqgate_err: str
        if self._fqgate_usable():
            try:
                data = await self.fqgate.quote(securities, market_group)
                self._mark_recovered()
                return "fqgate", data
            except FQGateUnavailable as exc:
                fqgate_err = str(exc)
                self._fqgate_down_until = time.monotonic() + _FQGATE_DOWN_TTL
                self._fqgate_last_error = fqgate_err
                logger.warning("FQGate 不可用，走受控端行情兜底：%s", exc)
        else:
            fqgate_err = self._fqgate_last_error or "FQGate 不可用"

        if time.monotonic() < self._trader_down_until:
            raise MarketUnavailable(
                f"FQGate 与受控端均不可用：{fqgate_err}；{self._trader_down_reason}")
        try:
            result = await self.trader.market_quote(securities, market_group)
        except TraderOffline:
            raise MarketUnavailable(
                f"FQGate 与受控端均不可用：{fqgate_err}") from None
        except TraderTimeout as exc:
            raise MarketUnavailable(
                f"FQGate 不可用且受控端行情超时：{exc}") from exc
        if not result.ok:
            reason = f"FQGate 不可用且受控端行情失败：{result.message}"
            if _is_unsupported(result.message):
                # 受控端这版根本没实现行情转发：记下来，TTL 内不再等它
                self._mark_trader_down(f"受控端不支持行情兜底（{result.message}）")
            raise MarketUnavailable(reason) from None
        data = result.data if isinstance(result.data, dict) else {"data": result.data}
        return "trader_fallback", data

    async def klines(self, market: str, code: str, **kw: Any) -> tuple[str, list[dict[str, Any]]]:
        """历史 K 线。返回 (source, rows)。"""
        fqgate_err: str
        if self._fqgate_usable():
            try:
                rows = await self.fqgate.klines(market, code, **kw)
                self._mark_recovered()
                return "fqgate", rows
            except FQGateUnavailable as exc:
                fqgate_err = str(exc)
                self._fqgate_down_until = time.monotonic() + _FQGATE_DOWN_TTL
                self._fqgate_last_error = fqgate_err
                logger.warning("FQGate 不可用，走受控端 K 线兜底：%s", exc)
        else:
            fqgate_err = self._fqgate_last_error or "FQGate 不可用"

        if time.monotonic() < self._trader_down_until:
            raise MarketUnavailable(
                f"FQGate 与受控端均不可用：{fqgate_err}；{self._trader_down_reason}")
        try:
            result = await self.trader.market_klines(market, code, **kw)
        except TraderOffline:
            raise MarketUnavailable(
                f"FQGate 与受控端均不可用：{fqgate_err}") from None
        except TraderTimeout as exc:
            raise MarketUnavailable(
                f"FQGate 不可用且受控端 K 线超时：{exc}") from exc
        if not result.ok:
            reason = f"FQGate 不可用且受控端 K 线失败：{result.message}"
            if _is_unsupported(result.message):
                self._mark_trader_down(f"受控端不支持行情兜底（{result.message}）")
            raise MarketUnavailable(reason) from None
        rows = _normalize_klines_data(result.data)
        return "trader_fallback", rows

    # --- FQGate 直连行情（无受控端兜底） -------------------------------------
    # 以下能力受控端不转发，仅 FQGate 直连；失败统一抛 MarketUnavailable。

    # --- 自动选股用的目录与批量快照 -------------------------------------------

    async def catalog_cn(self, *, page_size: int = 1000,
                         max_items: int = 6000) -> list[dict[str, str]]:
        """A 股目录（``stock-cn`` 分页），返回 ``symbol/market/code/name``。

        只走 FQGate 直连：目录是选股入口，兜底端不转发该能力。
        """
        page_size = max(1, min(int(page_size), 1000))
        max_items = max(1, int(max_items))
        items: list[dict[str, str]] = []
        offset = 0
        while offset < max_items:
            _, data = await self._direct(
                self.fqgate.stock_cn(page_size, offset), "stock_cn")
            rows = _hx_records(data)
            if not rows:
                break
            for row in rows:
                item = _catalog_item(row)
                if item is not None:
                    items.append(item)
                if len(items) >= max_items:
                    break
            if len(rows) < page_size:
                break
            offset += page_size
        return items

    async def quote_snapshots(
        self, symbols: Iterable[str], *,
        batch_size: int = 100, concurrency: int = 8,
        strict: bool = False,
    ) -> list[dict[str, Any]]:
        """批量实时快照，统一成 ``symbol/price/prev_close/amount/volume``。

        FQGate 限制单次 100 个，这里按批并发；单批失败只跳过该批，不拖垮整轮选股。
        返回顺序不保证，调用方按成交额自行排序。``strict=True`` 时若所有批次都失败，
        抛 ``MarketUnavailable`` 并带上首批错误，避免调用方把「行情挂了」误报成
        「行情在线但没有报价」。
        """
        pending = [str(s).strip().upper() for s in symbols if str(s).strip()]
        if not pending:
            return []
        batch_size = max(1, min(int(batch_size), 100))
        # FQGate 的 realtime 接口一次只能查**同一个市场**：把沪/深混在一批会整批 400
        # （code=1003 请求内容不完整）。这里先按市场分组，再在组内按 batch_size 切批。
        by_market: dict[str, list[str]] = {}
        for sec in pending:
            if len(sec) < 5:
                continue
            by_market.setdefault(sec[:4], []).append(sec)
        batches = [group[i:i + batch_size]
                   for group in by_market.values()
                   for i in range(0, len(group), batch_size)]
        sem = asyncio.Semaphore(max(1, int(concurrency)))
        out: list[dict[str, Any]] = []
        errors: list[str] = []

        async def run(batch: list[str]) -> None:
            async with sem:
                try:
                    # 分组只约束"同批同市场"；接口分组固定 cn，混市场会 400
                    _, data = await self.quote(batch)
                except (MarketUnavailable, ValueError) as exc:
                    logger.warning("批量行情失败（%d 个）：%s", len(batch), exc)
                    if strict:
                        errors.append(str(exc))
                    return
                for row in _hx_records(data):
                    snap = _quote_snapshot(row)
                    if snap is not None:
                        out.append(snap)

        await asyncio.gather(*(run(b) for b in batches))
        if strict and not out and errors:
            raise MarketUnavailable("批量行情失败：" + "；".join(dict.fromkeys(errors)))
        return out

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


def _is_unsupported(message: str | None) -> bool:
    """受控端明确回了「这个方法不支持」——不是超时、不是参数错，重试也没用。"""
    text = str(message or "")
    return "不支持" in text or "not supported" in text.lower() or "unsupported" in text.lower()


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


_CATALOG_CODE_RE = re.compile(r"^([A-Z]+)([0-9]{6})$")


def _field(cell: Any) -> Any:
    """FQGate hxfile 单元格 ``{"type","value"}`` → 值；兼容平铺格式。"""
    if isinstance(cell, dict) and "value" in cell:
        return cell.get("value")
    return cell


def _hx_records(data: Any) -> list[dict[str, Any]]:
    """把 ``records``（分段数组）展开成平铺行；兼容已解码的 data。"""
    if not isinstance(data, dict):
        return []
    payload = data.get("data")
    if isinstance(payload, dict):
        data = payload
    records = data.get("records")
    if isinstance(records, list):
        out: list[dict[str, Any]] = []
        for segment in records:
            if isinstance(segment, list):
                out.extend(r for r in segment if isinstance(r, dict))
            elif isinstance(segment, dict):
                out.append(segment)
        return out
    # 受控端兜底可能直接把行放在 data 里
    for key in ("rows", "items", "data"):
        value = data.get(key)
        if isinstance(value, list):
            return [r for r in value if isinstance(r, dict)]
    return []


def _catalog_item(row: dict[str, Any]) -> dict[str, str] | None:
    full = str(_field(row.get("5")) or "").strip().upper()
    match = _CATALOG_CODE_RE.match(full)
    if match is None:
        return None
    market, code = match.group(1), match.group(2)
    name = str(_field(row.get("55")) or "").strip()
    return {"symbol": full, "market": market, "code": code, "name": name}


def _quote_snapshot(row: dict[str, Any]) -> dict[str, Any] | None:
    full = str(_field(row.get("5")) or "").strip().upper()
    match = _CATALOG_CODE_RE.match(full)
    if match is None:
        return None

    def num(key: str) -> float:
        try:
            return float(_field(row.get(key)) or 0)
        except (TypeError, ValueError):
            return 0.0

    price = num("10")
    if price <= 0:
        return None
    return {
        "symbol": full,
        "market": match.group(1),
        "code": match.group(2),
        "name": str(_field(row.get("55")) or "").strip(),
        "price": price,
        "prev_close": num("6"),
        "volume": num("13"),
        "amount": num("19"),
    }

