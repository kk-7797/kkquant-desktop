"""取数路由：本地仓优先，网关兜底，失败可解释。

P2 只路由日线（``bar.daily``）。规则有意做得「保守」：

* 回测：本地仓够数就直接用，不再打网关——这是断网可复现的前提；
* 本地不够数才打网关，成功后写穿本地仓；网关失败则退回已有的那部分，
  同时写降级事件与覆盖缺口，绝不静默。
* 实盘/模拟：不吃缓存，只用网关，避免拿旧价出信号。

多源一致性只在「本地也有一份、网关又取到一份」时抽样比较，超容差只记
事件不自动改数——自动改数会让同一份回测今天和明天结果不同。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..clients.market import MarketService, MarketUnavailable
from .store import DataStore, canonical_symbol, normalize_bar_rows

logger = logging.getLogger(__name__)

__all__ = ["BarResolution", "DataResolver"]

_PRICE_TOL = 0.001   # 0.1%
_VOLUME_TOL = 0.005  # 0.5%


@dataclass
class BarResolution:
    symbol: str
    source: str
    rows: list[dict[str, Any]]
    quality: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def degraded(self) -> bool:
        return bool(self.quality.get("degraded"))


def _close_of(row: dict[str, Any]) -> float | None:
    try:
        return float(row.get("close"))
    except (TypeError, ValueError):
        return None


def _volume_of(row: dict[str, Any]) -> float | None:
    try:
        value = row.get("volume")
        return None if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return None


class DataResolver:
    def __init__(self, store: DataStore, market: MarketService) -> None:
        self.store = store
        self.market = market

    async def _klines(self, market: str, code: str,
                      count: int) -> tuple[str, list[dict[str, Any]]]:
        """兼容两种上游：MarketService 返回 (source, rows)，裸客户端只返回 rows。"""
        result = await self.market.klines(market, code, count=count)
        if isinstance(result, tuple) and len(result) == 2:
            return result
        return "fqgate", result

    async def resolve_bars(self, market: str, code: str, *, count: int = 250,
                           mode: str = "backtest", adjust: str = "none",
                           write_through: bool = True) -> BarResolution:
        sym = canonical_symbol(f"{market}{code}")
        count = max(1, min(int(count or 250), 10000))
        local = self.store.bars(sym, count=count, adjust=adjust)

        # 回测且本地够数：直接返回，零网络依赖
        if mode == "backtest" and len(local) >= count:
            return BarResolution(sym, "local_store", local, {
                "degraded": False, "cached": True, "adjust": adjust,
                "requested": count, "returned": len(local),
            })

        try:
            source, raw = await self._klines(market, code, count)
        except MarketUnavailable as exc:
            if local and mode == "backtest":
                detail = {
                    "reason": "gateway_unavailable",
                    "error": str(exc)[:300],
                    "requested": count,
                    "returned": len(local),
                }
                self.store.add_quality_event(
                    "bar.daily", "local_store", "degraded", symbol=sym,
                    as_of=str(local[-1].get("date") or ""), detail=detail)
                self.store.record_gap(
                    sym, "bar.daily", str(local[0].get("date") or ""),
                    str(local[-1].get("date") or ""),
                    f"history_shortfall:requested={count},available={len(local)}")
                # 区间内缺口与"历史长度不足"是两件事：前者是数据坏了（中间缺交易日），
                # 后者是缓存还没回溯那么远。用本机日历（全标的日期并集）逐日比对。
                holes = self.store.missing_dates(
                    sym, start=str(local[0].get("date") or ""),
                    end=str(local[-1].get("date") or ""), adjust=adjust)
                if holes:
                    self.store.record_gap(
                        sym, "bar.daily", holes[0], holes[-1],
                        f"calendar_gap:missing={len(holes)}")
                    self.store.add_quality_event(
                        "bar.daily", "local_store", "gap", symbol=sym,
                        as_of=holes[0],
                        detail={"missing": len(holes), "samples": holes[:20],
                                "adjust": adjust})
                logger.warning("行情不可用，回测改用本地仓 %s（%s/%s 根）：%s",
                               sym, len(local), count, exc)
                return BarResolution(sym, "local_store_fallback", local, {
                    "degraded": True, "cached": True, "adjust": adjust,
                    "requested": count, "returned": len(local),
                    "reason": "gateway_unavailable",
                }, [f"行情不可用，使用本地缓存 {len(local)} 根（请求 {count} 根）"])
            raise

        rows = normalize_bar_rows(raw)
        if write_through and mode == "backtest" and rows:
            try:
                self.store.upsert_bars(sym, rows, adjust=adjust, source=source)
            except Exception as exc:  # 缓存失败不能拖垮回测
                logger.warning("写入本地仓失败 %s：%s", sym, exc)

        warnings: list[str] = []
        if local and rows:
            bad = self._inconsistent(local, rows)
            if bad:
                self.store.add_quality_event(
                    "bar.daily", source, "inconsistent", symbol=sym,
                    as_of=bad[0]["date"], detail={"samples": bad, "adjust": adjust})
                warnings.append("本地缓存与网关数据在抽样日不一致，已记事件未自动改数")
        return BarResolution(sym, source, rows, {
            "degraded": False, "cached": False, "adjust": adjust,
            "requested": count, "returned": len(rows),
        }, warnings)

    async def sync_bars(self, market: str, code: str, *, count: int = 250,
                        adjust: str = "none") -> dict[str, Any]:
        """显式把一只标的的日线灌进本地仓，供断网回测预暖。"""
        sym = canonical_symbol(f"{market}{code}")
        try:
            source, raw = await self._klines(market, code, count)
        except MarketUnavailable as exc:
            self.store.add_quality_event(
                "bar.daily", "fqgate", "sync_failed", symbol=sym,
                detail={"error": str(exc)[:300], "requested": count})
            raise
        rows = normalize_bar_rows(raw)
        written = self.store.upsert_bars(sym, rows, adjust=adjust, source=source)
        return {"symbol": sym, "source": source, "written": written,
                "adjust": adjust, "startDate": rows[0]["date"] if rows else None,
                "endDate": rows[-1]["date"] if rows else None}

    @staticmethod
    def _inconsistent(local: list[dict[str, Any]],
                      fresh: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """抽样首/中/末重叠日；只报超容差项。"""
        old = {str(r.get("date")): r for r in local}
        overlap = [r for r in fresh if str(r.get("date")) in old]
        if not overlap:
            return []
        picks = {0, len(overlap) // 2, len(overlap) - 1}
        bad: list[dict[str, Any]] = []
        for idx in sorted(picks):
            row = overlap[idx]
            prev = old[str(row["date"])]
            new_close, old_close = _close_of(row), _close_of(prev)
            new_vol, old_vol = _volume_of(row), _volume_of(prev)
            reasons = []
            if new_close and old_close and \
                    abs(new_close - old_close) / max(abs(old_close), 1e-9) > _PRICE_TOL:
                reasons.append("close")
            if new_vol and old_vol and \
                    abs(new_vol - old_vol) / max(abs(old_vol), 1e-9) > _VOLUME_TOL:
                reasons.append("volume")
            if reasons:
                bad.append({"date": row["date"], "fields": reasons,
                            "localClose": old_close, "freshClose": new_close})
        return bad
