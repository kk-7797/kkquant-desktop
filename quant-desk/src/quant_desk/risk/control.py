"""本机风控：系统级兜底平仓（参考 Vue 端规则）。

单机模式的持仓在本地模拟盘账本里，因此自动扫描只针对模拟盘持仓：
命中规则后用最新价卖出可用数量，并落一条 risk_event 供界面追溯。
实盘持仓当前没有成本价（RunInstance.positions 只有数量），不做自动强平，
避免用错误成本价误平真实仓位。
"""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..monitor.engine import is_trading_hours
from ..paper_trading import PaperTradingAccount
from ..rewards import RewardStore
from .exit_rules import ExitRule, evaluate_rule, merge_rules

if TYPE_CHECKING:  # 仅类型注解：运行时不导入，避免 clients.market ⇄ risk 的循环依赖
    from ..clients.market import MarketService

__all__ = ["RiskControlService"]

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS risk_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS risk_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL DEFAULT '',
    rule TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    qty INTEGER NOT NULL DEFAULT 0,
    price REAL NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_risk_event_ts ON risk_event(id DESC);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _split_symbol(symbol: str) -> tuple[str, str] | None:
    """与 runner.manager._split_symbol 同规则（避免跨层反向依赖）。"""
    s = (symbol or "").strip().upper()
    if len(s) > 6 and s[:4] in ("USHA", "USZA", "USHB", "USZB"):
        return s[:4], s[4:]
    if s.isdigit() and len(s) == 6:
        return ("USHA" if s[0] in ("5", "6", "9") else "USZA"), s
    return None


class RiskControlService:
    """风控配置、扫描、强平与事件持久化。"""

    FEATURE = "risk_control"

    def __init__(self, db_path: str | Path, paper: PaperTradingAccount,
                 market: "MarketService", rewards: RewardStore,
                 tick_interval: int = 30) -> None:
        self._db_path = str(db_path)
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_DDL)
        self.paper = paper
        self.market = market
        self.rewards = rewards
        self.tick_interval = max(int(tick_interval), 5)
        self.enabled = False
        self.rules: list[ExitRule] = merge_rules(None)
        self._task: asyncio.Task | None = None
        # T+1 跳过原因去重：同一标的同一个原因只记一次，避免每 30 秒刷屏
        self._skip_noted: dict[str, str] = {}
        self._load()

    # --- 存储 -----------------------------------------------------------------

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _load(self) -> None:
        with self._conn() as conn:
            rows = conn.execute("SELECT key, value FROM risk_config").fetchall()
        config = {r["key"]: r["value"] for r in rows}
        self.enabled = config.get("enabled") == "1"
        try:
            raw = json.loads(config.get("rules") or "[]")
            self.rules = merge_rules(raw if isinstance(raw, list) else None)
        except (ValueError, TypeError):
            self.rules = merge_rules(None)

    def _save(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO risk_config (key, value) VALUES ('enabled', ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                ("1" if self.enabled else "0",))
            conn.execute(
                """INSERT INTO risk_config (key, value) VALUES ('rules', ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (json.dumps([r.to_dict() for r in self.rules], ensure_ascii=False),))

    def _add_event(self, symbol: str, rule: str, reason: str,
                   qty: int = 0, price: float = 0.0, ok: bool = False,
                   detail: dict[str, Any] | None = None) -> dict[str, Any]:
        ts = _now()
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO risk_event
                   (ts, symbol, rule, reason, qty, price, ok, detail)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (ts, symbol, rule, reason, qty, price, 1 if ok else 0,
                 json.dumps(detail or {}, ensure_ascii=False)))
            event_id = cur.lastrowid
        return {"id": event_id, "ts": ts, "symbol": symbol, "rule": rule,
                "reason": reason, "qty": qty, "price": price, "ok": ok,
                "detail": detail or {}}

    def events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM risk_event ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 200)),)).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                detail = json.loads(r["detail"] or "{}")
            except ValueError:
                detail = {}
            out.append({
                "id": r["id"], "ts": r["ts"], "symbol": r["symbol"],
                "rule": r["rule"], "reason": r["reason"], "qty": int(r["qty"]),
                "price": float(r["price"]), "ok": bool(r["ok"]),
                "detail": detail,
            })
        return out

    # --- 对外 -----------------------------------------------------------------

    def is_unlocked(self) -> bool:
        # 兑换门槛已于 2026-11-20 取消：rewards 对已知功能恒返回 True，这里保留
        # 方法名是为了让旧调用点（状态返回、扫描循环）不用逐个改。
        return self.rewards.is_unlocked(self.FEATURE)

    def _require_unlocked(self) -> None:
        if not self.is_unlocked():
            raise PermissionError("风控能力不可用：功能键未注册")

    def update(self, *, enabled: bool | None = None,
               rules: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        self._require_unlocked()
        if enabled is not None:
            self.enabled = bool(enabled)
        if rules is not None:
            self.rules = merge_rules(rules)
        self._save()
        return {"enabled": self.enabled,
                "rules": [r.to_dict() for r in self.rules]}

    async def status(self) -> dict[str, Any]:
        unlocked = self.is_unlocked()
        base = {
            "unlocked": unlocked,
            "enabled": self.enabled if unlocked else False,
            "rules": [r.to_dict() for r in self.rules],
            "trading": is_trading_hours(datetime.now()),
            "positions": [],
            "events": self.events() if unlocked else [],
            "liveNote": "实盘持仓未记录成本价，本期自动强平只作用于模拟盘；实盘请用通道自带的一键全平。",
        }
        if not unlocked:
            return base
        base["positions"] = await self.position_rows()
        return base

    async def position_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for symbol, pos in list(self.paper.positions.items()):
            last_price = await self._last_price(symbol)
            price_source = "market"
            if last_price <= 0:
                last_price = pos.avg_cost
                price_source = "cost"
            pnl = (last_price - pos.avg_cost) * pos.qty
            pnl_pct = (last_price / pos.avg_cost - 1) if pos.avg_cost else 0.0
            rows.append({
                "symbol": symbol,
                "qty": pos.qty,
                "available": pos.available_qty,
                "avgCost": round(pos.avg_cost, 4),
                "lastPrice": round(last_price, 4),
                "priceSource": price_source,
                "pnl": round(pnl, 2),
                "pnlPct": round(pnl_pct * 100, 2),
                "highestPrice": round(pos.highest_price, 4),
                "openedAt": pos.opened_at,
            })
        rows.sort(key=lambda r: r["symbol"])
        return rows

    async def scan(self) -> list[dict[str, Any]]:
        """扫描一次模拟盘持仓；未解锁或未启用时不动作。

        范围说明（2026-11-21 审查）：这里**只覆盖模拟盘**。实盘持仓的止损/止盈由每个
        run 自己的 tick 循环执行（``runner/manager.py::_risk_exits``），本后台不碰实盘：
        tick 停摆（休市、引擎重启恢复失败、通道卡死）时实盘没有第二道兜底，属于已知限制。
        取不到行情价时不再静默跳过，会落一条 ``price_unavailable`` 事件（同因去重）。
        """
        if not self.is_unlocked() or not self.enabled:
            return []

        now = datetime.now()
        fired: list[dict[str, Any]] = []
        for symbol, pos in list(self.paper.positions.items()):
            price = await self._last_price(symbol)
            if price <= 0:
                # 取不到价以前是静默 continue：用户以为风控在守，其实这一轮什么都没查。
                # 至少留一条事件（同因去重，不对每个 tick 刷屏），让"风控没生效"可见。
                skip_reason = "行情不可用（取不到有效价），本轮跳过风控检查"
                if self._skip_noted.get(symbol) != skip_reason:
                    self._skip_noted[symbol] = skip_reason
                    fired.append(self._add_event(
                        symbol, "price_unavailable", skip_reason, price=0.0, ok=False))
                continue
            if price > (pos.highest_price or 0):
                pos.highest_price = price
            holding_minutes = self._holding_minutes(pos.opened_at, now)

            reason = ""
            hit_rule = ""
            for rule in self.rules:
                reason = evaluate_rule(
                    rule, avg_cost=pos.avg_cost, last_price=price,
                    qty=pos.qty, highest_price=pos.highest_price,
                    holding_minutes=holding_minutes, now=now)
                if reason:
                    hit_rule = rule.type
                    break
            if not reason:
                self._skip_noted.pop(symbol, None)
                continue

            if pos.available_qty <= 0:
                skip_reason = f"{reason}（T+1：今日买入不可卖，明日再执行）"
                if self._skip_noted.get(symbol) != skip_reason:
                    self._skip_noted[symbol] = skip_reason
                    fired.append(self._add_event(
                        symbol, hit_rule, skip_reason,
                        qty=0, price=price, ok=False))
                continue

            qty = pos.available_qty
            result = self.paper.sell(symbol, qty, price)
            if result.get("ok"):
                self._skip_noted.pop(symbol, None)
                fired.append(self._add_event(
                    symbol, hit_rule, reason, qty=qty, price=price, ok=True,
                    detail={"source": "auto"}))
            else:
                fired.append(self._add_event(
                    symbol, hit_rule, f"{reason}；卖出失败：{result.get('reason')}",
                    qty=qty, price=price, ok=False))
        return fired

    async def force_close_all(self) -> dict[str, Any]:
        """手动一键强平：卖出模拟盘全部可用持仓。"""
        self._require_unlocked()
        closed: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for symbol, pos in list(self.paper.positions.items()):
            price = await self._last_price(symbol)
            if price <= 0:
                price = pos.avg_cost
            if pos.available_qty <= 0:
                skipped.append({"symbol": symbol, "reason": "T+1：今日买入不可卖"})
                continue
            qty = pos.available_qty
            result = self.paper.sell(symbol, qty, price)
            if result.get("ok"):
                closed.append({"symbol": symbol, "qty": qty, "price": price})
                self._add_event(symbol, "MANUAL", "手动全部强平",
                                qty=qty, price=price, ok=True,
                                detail={"source": "manual"})
            else:
                skipped.append({"symbol": symbol,
                                "reason": str(result.get("reason") or "卖出失败")})
                self._add_event(symbol, "MANUAL",
                                f"手动强平失败：{result.get('reason')}",
                                qty=qty, price=price, ok=False,
                                detail={"source": "manual"})
        return {"closed": closed, "skipped": skipped}

    # --- 后台任务 -------------------------------------------------------------

    async def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            try:
                if is_trading_hours(datetime.now()):
                    await self.scan()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 后台扫描不允许死
                logger.warning("风控扫描失败：%s", exc)
            await asyncio.sleep(self.tick_interval)

    # --- 内部 -----------------------------------------------------------------

    async def _last_price(self, symbol: str) -> float:
        parts = _split_symbol(symbol)
        if parts is None:
            return 0.0
        market_name, code = parts
        try:
            _source, klines = await self.market.klines(
                market_name, code, count=1, interval="day")
        except Exception:  # noqa: BLE001 - 行情不可用时按成本价展示，不触发风控
            return 0.0
        if not klines:
            return 0.0
        row = klines[-1]
        for key in ("close", "收盘", "price", "c"):
            try:
                value = float(row.get(key) or 0)
                if value > 0:
                    return value
            except (TypeError, ValueError):
                continue
        return 0.0

    @staticmethod
    def _holding_minutes(opened_at: str, now: datetime) -> float | None:
        if not opened_at:
            return None
        try:
            start = datetime.fromisoformat(opened_at)
        except ValueError:
            return None
        return max(0.0, (now - start).total_seconds() / 60.0)
