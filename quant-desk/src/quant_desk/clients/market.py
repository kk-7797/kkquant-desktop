"""行情聚合层：所有行情统一来源 kkdate 本机行情网关。

客户端不再连接其它行情网关，也不再拿受控端当行情兜底：
行情取不到就如实报「kkdate 不可用」，由用户检查/启动 kkdate。这样策略端不会
因为一条静默兜底路径，误以为行情来自用户以为的那个源。
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Iterable
from enum import Enum
from typing import Any, Protocol

from .kkdate import KKDateUnavailable
from .trader import TraderClient

logger = logging.getLogger(__name__)

__all__ = ["Availability", "MarketProvider", "MarketService", "MarketUnavailable"]


class Availability(str, Enum):  # noqa: UP042 —— 不换 StrEnum：str(member) 的返回会从
    # "Availability.AVAILABLE" 变成 "AVAILABLE"，日志与 /market/health 的字符串比对都会跟着变
    """行情 Provider 可用性三态，与 kkdate `/v1/health` 的 status 对齐。"""

    AVAILABLE = "AVAILABLE"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"


class MarketProvider(Protocol):
    """行情唯一内核的调用契约：quant-desk 只依赖这三个方法。"""

    async def quote(self, securities: list[str], market_group: str = "cn") -> Any: ...

    async def klines(self, market: str, code: str, **kw: Any) -> Any: ...

    async def health(self) -> dict[str, Any]: ...

# kkdate 不可用的短期记忆：网关没启动时避免每刷一次页面都重付连接超时。
_KKDATE_DOWN_TTL = 30.0


class MarketUnavailable(RuntimeError):
    """kkdate 行情网关不可用，行情彻底中断。"""


class MarketService:
    """行情聚合：只走 kkdate。

    用法::

        source, data = await market.quote(["USHA600000"])
        source, rows = await market.klines("USHA", "600000", count=100)
    """

    def __init__(self, kkdate: Any, trader: TraderClient | None = None) -> None:
        self.kkdate = kkdate
        self.trader = trader
        self._gateway_down_until = 0.0
        self._gateway_last_error = ""
        self._availability = Availability.UNAVAILABLE
        self._availability_detail: dict[str, Any] = {}

    @property
    def fqgate(self) -> Any:
        """兼容旧读取点：语义就是 kkdate 客户端。"""
        return self.kkdate

    @fqgate.setter
    def fqgate(self, value: Any) -> None:
        self.kkdate = value

    def _kkdate_usable(self) -> bool:
        return time.monotonic() >= self._gateway_down_until

    def _mark_recovered(self) -> None:
        self._gateway_down_until = 0.0
        self._gateway_last_error = ""

    def _set_availability(self, status: Availability, detail: str = "") -> None:
        self._availability = status
        self._availability_detail = {
            "status": status.value,
            "detail": detail,
            "checked_at": time.time(),
        }

    async def probe(self) -> dict[str, Any]:
        """主动探测 kkdate `/v1/health`，只更新状态，不改变业务调用路径。"""
        try:
            health = await self.kkdate.health()
        except Exception as exc:  # noqa: BLE001 - 探测失败必须如实降级
            self._gateway_down_until = time.monotonic() + _KKDATE_DOWN_TTL
            self._gateway_last_error = str(exc)
            self._set_availability(Availability.UNAVAILABLE, str(exc))
            return dict(self._availability_detail)
        state = str(health.get("status") or "").lower()
        stale = bool(health.get("stale"))
        if state == "ok" and not stale:
            self._mark_recovered()
            self._set_availability(Availability.AVAILABLE, "health=ok")
        elif state in ("ok", "degraded") or stale:
            self._set_availability(Availability.DEGRADED, f"health={state} stale={stale}")
        else:
            self._gateway_down_until = time.monotonic() + _KKDATE_DOWN_TTL
            self._gateway_last_error = f"health={state or 'unknown'}"
            self._set_availability(Availability.UNAVAILABLE, self._gateway_last_error)
        return dict(self._availability_detail)

    def availability(self) -> dict[str, Any]:
        """当前状态；30s 短路期内直接返回 UNAVAILABLE，与业务闸门一致。"""
        if not self._kkdate_usable() and self._availability != Availability.UNAVAILABLE:
            return {
                "status": Availability.UNAVAILABLE.value,
                "detail": self._gateway_last_error or "近期连接失败（30s 短路）",
                "checked_at": self._availability_detail.get("checked_at"),
            }
        return dict(self._availability_detail) or {
            "status": self._availability.value,
            "detail": "",
            "checked_at": None,
        }

    async def quote(self, securities: list[str],
                    market_group: str = "cn") -> tuple[str, dict[str, Any]]:
        """实时快照。返回 (source, data)。source 固定为 ``kkdate``。"""
        if not self._kkdate_usable():
            raise MarketUnavailable(
                f"kkdate 行情网关不可用：{self._gateway_last_error or '近期连接失败'}")
        try:
            data = await self.kkdate.quote(securities, market_group)
            self._mark_recovered()
            self._set_availability(Availability.AVAILABLE, "quote 取数成功")
            return "kkdate", data
        except KKDateUnavailable as exc:
            self._gateway_down_until = time.monotonic() + _KKDATE_DOWN_TTL
            self._gateway_last_error = str(exc)
            self._set_availability(Availability.UNAVAILABLE, str(exc))
            logger.warning("kkdate 行情不可用：%s", exc)
            raise MarketUnavailable(f"kkdate 行情不可用：{exc}") from exc

    async def klines(self, market: str, code: str, **kw: Any) -> tuple[str, list[dict[str, Any]]]:
        """历史 K 线。返回 (source, rows)。source 固定为 ``kkdate``。"""
        if not self._kkdate_usable():
            raise MarketUnavailable(
                f"kkdate 行情网关不可用：{self._gateway_last_error or '近期连接失败'}")
        try:
            rows = await self.kkdate.klines(market, code, **kw)
            self._mark_recovered()
            self._set_availability(Availability.AVAILABLE, "klines 取数成功")
            return "kkdate", rows
        except KKDateUnavailable as exc:
            self._gateway_down_until = time.monotonic() + _KKDATE_DOWN_TTL
            self._gateway_last_error = str(exc)
            self._set_availability(Availability.UNAVAILABLE, str(exc))
            logger.warning("kkdate K 线不可用：%s", exc)
            raise MarketUnavailable(f"kkdate K 线不可用：{exc}") from exc

    # --- kkdate 直连行情（无兜底） ------------------------------------------

    # --- 自动选股用的目录与批量快照 -------------------------------------------

    async def catalog_cn(self, *, page_size: int = 1000,
                         max_items: int = 6000) -> list[dict[str, str]]:
        """A 股目录：kkdate 不提供，明确报不支持，不再回退其它行情源。"""
        raise MarketUnavailable(
            "kkdate 行情网关暂不提供 A 股证券目录：请在启动策略时手工填写标的池")

    async def quote_snapshots(
        self, symbols: Iterable[str], *,
        batch_size: int = 100, concurrency: int = 8,
        strict: bool = False,
    ) -> list[dict[str, Any]]:
        """批量实时快照，统一成 ``symbol/price/prev_close/amount/volume``。

        kkdate 单次最多 200 只，这里按批并发；单批失败只跳过该批，不拖垮整轮选股。
        返回顺序不保证，调用方按成交额自行排序。``strict=True`` 时若所有批次都失败，
        抛 ``MarketUnavailable`` 并带上首批错误，避免调用方把「行情挂了」误报成
        「行情在线但没有报价」。
        """
        pending = [str(s).strip().upper() for s in symbols if str(s).strip()]
        if not pending:
            return []
        batch_size = max(1, min(int(batch_size), 200))
        batches = [pending[i:i + batch_size]
                   for i in range(0, len(pending), batch_size)]
        sem = asyncio.Semaphore(max(1, int(concurrency)))
        out: list[dict[str, Any]] = []
        errors: list[str] = []

        async def run(batch: list[str]) -> None:
            async with sem:
                try:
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
            return "kkdate", await coro
        except KKDateUnavailable as exc:
            raise MarketUnavailable(f"kkdate {label} 不可用：{exc}") from exc

    async def trading_status(self, market: str, code: str) -> tuple[str, Any]:
        """交易状态。返回 (source, data)。"""
        return await self._direct(self.kkdate.trading_status(market, code),
                                  "trading_status")

    async def depth(self, securities: list[dict[str, str]] | list[str]) -> tuple[str, Any]:
        """五档盘口。返回 (source, data)。"""
        return await self._direct(self.kkdate.depth(securities), "depth")

    async def tick(self, market: str, code: str) -> tuple[str, Any]:
        """成交明细。返回 (source, data)。"""
        return await self._direct(self.kkdate.tick(market, code), "tick")

    async def corporate_action(self, market: str, code: str) -> tuple[str, Any]:
        """除权除息。返回 (source, data)。"""
        return await self._direct(self.kkdate.corporate_action(market, code),
                                  "corporate_action")

    async def intraday(self, market: str, code: str) -> tuple[str, Any]:
        """当日分时。返回 (source, data)。"""
        return await self._direct(self.kkdate.intraday(market, code), "intraday")


def _is_unsupported(message: str | None) -> bool:
    """受控端明确回了「这个方法不支持」——不是超时、不是参数错，重试也没用。"""
    text = str(message or "")
    return "不支持" in text or "not supported" in text.lower() or "unsupported" in text.lower()


def _normalize_klines_data(data: Any) -> list[dict[str, Any]]:
    """把网关返回的 K 线数据归一化成 list[dict]，与 kkdate 口径一致。"""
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
    """hxfile 单元格 ``{"type","value"}`` → 值；兼容平铺格式。"""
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
    # 网关可能直接把行放在 data 里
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

    def num_opt(key: str) -> float | None:
        """源没给就留 None，与「真零成交」区分开。

        原来缺字段一律补 0.0，下游 ``assess_quote`` 收盘后会把它读成
        「当日无成交（疑似停牌）」→ 整仓被排除在今日盈亏之外。停牌本身
        应当由源返回的 0 判定，缺失不等于零成交。
        """
        raw = _field(row.get(key))
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    price = num("10")
    if price <= 0:
        return None
    prev_close = num("6")
    has_prev = prev_close > 0
    change = round(price - prev_close, 4) if has_prev else None
    pct_chg = round((price / prev_close - 1) * 100, 4) if has_prev else None
    return {
        "symbol": full,
        "market": match.group(1),
        "code": match.group(2),
        "name": str(_field(row.get("55")) or "").strip(),
        "price": price,
        "prev_close": prev_close,
        "change": change,
        "pctChg": pct_chg,
        "volume": num_opt("13"),
        "amount": num_opt("19"),
        # kkdate Quote 尚无流通股本/换手率字段：缺失保持 None，不拿成交量估算换手。
        "turnoverRate": num_opt("turnoverRate"),
        "ts": _ts_ms(_field(row.get("ts"))),
    }


def _ts_ms(value: Any) -> int | None:
    """上游时间戳（ISO 字符串或秒/毫秒数字）归一为毫秒；认不出留 None。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if value <= 0:
            return None
        return int(value if value > 1e12 else value * 1000)
    text = str(value).strip()
    if not text:
        return None
    try:
        from datetime import datetime

        return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None

