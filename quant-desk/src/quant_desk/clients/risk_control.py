"""本机风控：系统级兜底平仓（执行壳）。

两层扫描：
- 模拟盘持仓：本地账本里自带成本价，命中规则直接用最新价卖出；
- 实盘运行实例：作为 run tick 停摆时的第二道兜底，成本价取 run 成交回写的
  ``position_meta``，可卖数量以券商持仓快照为准，下单统一走 RunManager
  （通道就绪 + 交易规则 + 委托台账）。成本价缺失时只告警不强平——用 0 或
  猜的成本价去平真实仓位比不平更危险。

归属（S3 / B4）：本模块是**执行壳**，随客户端分发。规则合并与判定在内核
``risk`` 句柄（``merge_rules`` / ``decide``）：阈值的默认值、优先级与命中口径
属于核心资产，客户端只负责取数、T+1/去重判断与下单。命中规则后落一条
``risk_event`` 供界面追溯。
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..paper_trading import PaperTradingAccount
from ..rewards import RewardStore
from .hours import is_trading_hours

if TYPE_CHECKING:  # 仅类型注解：运行时不导入
    from .market import MarketService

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


# 券商持仓行字段别名：fqgate 插件与 guling 受控端字段口径不同，取首个命中。
_CODE_KEYS = ("symbol", "stock_no", "stock_code", "code", "stockCode",
              "securityCode", "证券代码", "代码")
_HOLD_QTY_KEYS = ("qty", "quantity", "current_amount", "amount", "stock_amount",
                  "total_amount", "持仓数量", "数量")
_AVAIL_QTY_KEYS = ("available_qty", "available", "available_amount",
                   "enable_amount", "can_use_volume", "usable_amount",
                   "可用数量", "可用余额", "可卖数量", "可用股数")


def _flatten_holdings(payload: Any) -> list[dict[str, Any]]:
    """把任意信封形状的持仓返回摊平成行列表（认不出的行直接丢弃）。"""
    node: Any = payload
    for _ in range(4):
        if not isinstance(node, dict):
            break
        hit = None
        for key in ("data", "result", "positions", "items", "rows", "list"):
            value = node.get(key)
            if value not in (None, "", [], {}):
                hit = value
                break
        if hit is None:
            break
        node = hit
    if isinstance(node, list):
        return [row for row in node if isinstance(row, dict)]
    if isinstance(node, dict):
        rows: list[dict[str, Any]] = []
        for symbol, value in node.items():
            if isinstance(value, dict):
                rows.append({"symbol": symbol, **value})
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                rows.append({"symbol": symbol, "qty": value})
        return rows
    return []


def _code_of(row: dict[str, Any]) -> str:
    """持仓行的标的代码：归一成纯 6 位代码（``USHA600000`` → ``600000``）。"""
    for key in _CODE_KEYS:
        text = str(row.get(key) or "").strip().upper()
        if not text:
            continue
        for prefix in ("USHA", "USZA", "USHB", "USZB"):
            if text.startswith(prefix):
                text = text[len(prefix):]
                break
        digits = "".join(ch for ch in text if ch.isdigit())
        if digits:
            return digits[-6:]
    return ""


def _int_of(row: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        value = row.get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number == number:  # 排除 NaN
            return int(abs(number))
    return None


class RiskControlService:
    """风控配置、扫描、强平与事件持久化。"""

    FEATURE = "risk_control"

    def __init__(self, db_path: str | Path, paper: PaperTradingAccount,
                 market: MarketService, rewards: RewardStore, *,
                 risk: Any, tick_interval: int = 30) -> None:
        self._db_path = str(db_path)
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_DDL)
        self.paper = paper
        self.market = market
        self.rewards = rewards
        # 内核风险句柄（inproc 是本进程实现，http 是 kkcore 代理）：
        # 规则合并与判定都必须走它，客户端不持阈值逻辑。
        self._risk = risk
        # RunManager（由 app 启动时注入）：实盘兜底平仓需要 run 的成本价与下单通道
        self.runs: Any = None
        self.tick_interval = max(int(tick_interval), 5)
        self.enabled = False
        # 实盘兜底默认关闭：系统风控开关原本是给模拟盘用的，不能因为用户
        # 打开了模拟盘风控就自动获得"卖真实持仓"的权限，必须单独二次开启。
        self.live_enabled = False
        self._rules_raw: list[dict[str, Any]] = []
        self.rules: list[dict[str, Any]] = []
        self._rules_loaded = False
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
        self.live_enabled = config.get("live_enabled") == "1"
        try:
            raw = json.loads(config.get("rules") or "[]")
        except (ValueError, TypeError):
            raw = []
        self._rules_raw = raw if isinstance(raw, list) else []
        # 合并（补默认 / 纠坏配置 / 排序）在内核：这里只留原始 JSON，首次用到时再问
        self._rules_loaded = False

    async def ensure_rules(self) -> list[dict[str, Any]]:
        """按需向内核要一次合并后的规则；之后沿用内存结果。"""
        if not self._rules_loaded:
            self.rules = list(await self._risk.merge_rules(self._rules_raw))
            self._rules_loaded = True
        return self.rules

    def _save(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO risk_config (key, value) VALUES ('enabled', ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                ("1" if self.enabled else "0",))
            conn.execute(
                """INSERT INTO risk_config (key, value) VALUES ('live_enabled', ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                ("1" if self.live_enabled else "0",))
            conn.execute(
                """INSERT INTO risk_config (key, value) VALUES ('rules', ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (json.dumps(self.rules, ensure_ascii=False),))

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

    def attach_runs(self, runner: Any) -> None:
        """注入 RunManager：实盘兜底强平复用它的成本价、通道闸门与委托台账。"""
        self.runs = runner

    def is_unlocked(self) -> bool:
        # 兑换门槛已于 2026-11-20 取消：rewards 对已知功能恒返回 True，这里保留
        # 方法名是为了让旧调用点（状态返回、扫描循环）不用逐个改。
        return self.rewards.is_unlocked(self.FEATURE)

    def _require_unlocked(self) -> None:
        if not self.is_unlocked():
            raise PermissionError("风控能力不可用：功能键未注册")

    async def update(self, *, enabled: bool | None = None,
                     rules: list[dict[str, Any]] | None = None,
                     live_enabled: bool | None = None) -> dict[str, Any]:
        self._require_unlocked()
        await self.ensure_rules()
        if enabled is not None:
            self.enabled = bool(enabled)
        if live_enabled is not None:
            self.live_enabled = bool(live_enabled)
        if rules is not None:
            self.rules = list(await self._risk.merge_rules(rules))
        self._save()
        return {"enabled": self.enabled,
                "liveEnabled": self.live_enabled,
                "rules": list(self.rules)}

    async def status(self) -> dict[str, Any]:
        unlocked = self.is_unlocked()
        await self.ensure_rules()
        base = {
            "unlocked": unlocked,
            "enabled": self.enabled if unlocked else False,
            "liveEnabled": self.live_enabled if unlocked else False,
            "rules": list(self.rules),
            "trading": is_trading_hours(datetime.now()),
            "positions": [],
            "livePositions": [],
            "events": self.events() if unlocked else [],
            "liveNote": (
                "实盘兜底已开启：命中规则由后台自动卖出实盘持仓（成本缺失只告警）。"
                if self.live_enabled
                else "实盘兜底未开启：后台不会自动平实盘仓位，实盘仅由运行实例 tick 内止损止盈。"),
        }
        if not unlocked:
            return base
        base["positions"] = await self.position_rows()
        base["livePositions"] = await self.live_position_rows()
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

    async def live_position_rows(self) -> list[dict[str, Any]]:
        """在跑实盘实例的持仓快照：后台兜底真正守护的标的。

        成本价只认 run 成交回写的 ``position_meta``。缺失时不拿 0 或券商价硬算，
        而是 ``costMissing=True`` 让界面明确显示"只告警不强平"，避免假盈亏误导。
        """
        runner = self.runs
        if runner is None:
            return []
        try:
            runs = [r for r in runner.store.list(status="running")
                    if getattr(r, "mode", "") == "live"]
        except Exception as exc:  # noqa: BLE001 - 状态查询失败不该拖垮整个接口
            logger.warning("读取实盘运行实例失败：%s", exc)
            return []
        rows: list[dict[str, Any]] = []
        for run in runs:
            for symbol, raw_qty in list((run.positions or {}).items()):
                qty = int(raw_qty or 0)
                if qty <= 0:
                    continue
                meta = (run.position_meta or {}).get(symbol) or {}
                avg_cost = float(meta.get("avg_cost") or 0)
                price = await self._last_price(symbol) if avg_cost > 0 else 0.0
                valued = price > 0 and avg_cost > 0
                pnl = (price - avg_cost) * qty if valued else 0.0
                pnl_pct = (price / avg_cost - 1) if valued else 0.0
                rows.append({
                    "symbol": symbol,
                    "qty": qty,
                    "avgCost": round(avg_cost, 4),
                    "lastPrice": round(price, 4),
                    "priceSource": "market" if valued else "none",
                    "pnl": round(pnl, 2),
                    "pnlPct": round(pnl_pct * 100, 2),
                    "highestPrice": round(float(meta.get("high") or 0), 4),
                    "openedAt": str(meta.get("opened_at") or ""),
                    "runId": run.id,
                    "channel": str(getattr(run, "channel", "") or ""),
                    "costMissing": avg_cost <= 0,
                })
        rows.sort(key=lambda r: (r["channel"], r["symbol"]))
        return rows

    async def scan(self) -> list[dict[str, Any]]:
        """扫描一次持仓；未解锁或未启用时不动作。

        覆盖两块：
        1. 模拟盘账本（本机独立资金池）；
        2. 实盘运行实例（``_scan_live_positions``）：作为 run tick 停摆时的第二道
           兜底，成本价用 run 成交回写的 ``position_meta``，下单走 RunManager，
           不绕过通道就绪与交易规则。取不到行情价时不再静默跳过，会落一条
           ``price_unavailable`` 事件（同因去重）。
        """
        if not self.is_unlocked() or not self.enabled:
            return []

        await self.ensure_rules()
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

            # 判定在内核：客户端只把这一只持仓的现场送过去，阈值与优先级不在这边
            verdict = (await self._risk.decide(
                [{"symbol": symbol, "qty": pos.qty, "avg_cost": pos.avg_cost,
                  "last_price": price, "highest_price": pos.highest_price,
                  "holding_minutes": holding_minutes}],
                self.rules, now=now.isoformat()))[0]
            reason = verdict["reason"]
            hit_rule = verdict["rule"]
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
        # 实盘兜底是独立的第二道开关：总开关只代表模拟盘自动风控，
        # 不能顺带获得卖出真实持仓的权限。
        if self.live_enabled:
            fired.extend(await self._scan_live_positions(now))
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
        await self.ensure_rules()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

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

    async def _scan_live_positions(self, now: datetime) -> list[dict[str, Any]]:
        """实盘兜底扫描：run tick 停摆时仍按同一套退出规则平仓。

        几处刻意的 fail-closed：
        - 读不到券商持仓快照 → 只记事件不卖（不知道可卖数量就可能发出废单）；
        - 缺成本价 → 只告警（拿错成本价强平真实仓位比不平更危险）；
        - 已有未成交卖出委托 → 本轮跳过，等成交对账后再继续。
        """
        runner = self.runs
        if runner is None:
            return []
        runs = [r for r in runner.store.list(status="running")
                if getattr(r, "mode", "") == "live"
                and any(int(q or 0) > 0 for q in (r.positions or {}).values())]
        if not runs:
            return []

        fired: list[dict[str, Any]] = []
        snapshots: dict[str, dict[str, int] | None] = {}
        # 同一券商账户下多个实例可能持有同一标的：本轮已承诺卖出的数量要累计，
        # 否则各实例都按券商全量可用量下单，后发的会被柜台废单。
        committed: dict[tuple[str, str], int] = {}
        for run in runs:
            # 兜底发单后若 tick 已停摆，就没人做对账：成交/废单确认与持仓
            # 回写都会停在旧值（还可能被「未完成委托」永久拦住）。先对账。
            reconcile = getattr(runner, "reconcile_live", None)
            if callable(reconcile):
                run = (await reconcile(run.id)) or run
            channel = str(getattr(run, "channel", "") or "")
            if channel not in snapshots:
                snapshots[channel] = await self.broker_available(runner, channel)
            holdings = snapshots[channel]
            snap_key = f"live-pos:{channel}"
            if holdings is None:
                skip_reason = f"读不到 {channel} 券商持仓快照，本轮跳过实盘兜底"
                if self._skip_noted.get(snap_key) != skip_reason:
                    self._skip_noted[snap_key] = skip_reason
                    fired.append(self._add_event(
                        "", "live_position_unavailable", skip_reason, ok=False,
                        detail={"channel": channel}))
                continue
            self._skip_noted.pop(snap_key, None)

            pending_sells = {o["symbol"] for o in runner.store.list_open_orders(run.id)
                             if o.get("side") == "sell"}
            for symbol, raw_qty in list((run.positions or {}).items()):
                qty = int(raw_qty or 0)
                if qty <= 0:
                    continue
                parts = _split_symbol(symbol)
                if parts is None:
                    continue
                _market_name, code = parts
                key = f"live:{run.id}:{symbol}"

                meta = (run.position_meta or {}).get(symbol) or {}
                avg_cost = float(meta.get("avg_cost") or 0)
                if avg_cost <= 0:
                    reason = "实盘持仓缺少成本价，无法判断止损/止盈，仅告警不强平"
                    if self._skip_noted.get(key) != reason:
                        self._skip_noted[key] = reason
                        fired.append(self._add_event(
                            symbol, "live_cost_missing", reason, qty=qty, ok=False,
                            detail={"runId": run.id, "channel": channel}))
                    continue

                if symbol in pending_sells:
                    reason = "已有未成交的卖出委托，等待成交确认"
                    if self._skip_noted.get(key) != reason:
                        self._skip_noted[key] = reason
                        fired.append(self._add_event(
                            symbol, "live_order_pending", reason, qty=qty, ok=False,
                            detail={"runId": run.id, "channel": channel}))
                    continue

                available = int(holdings.get(code, 0)) \
                    - int(committed.get((channel, code), 0))
                if available <= 0:
                    reason = "券商可用持仓为 0（T+1、已挂单或已平仓），本轮跳过"
                    if self._skip_noted.get(key) != reason:
                        self._skip_noted[key] = reason
                        fired.append(self._add_event(
                            symbol, "live_no_available", reason, qty=qty, ok=False,
                            detail={"runId": run.id, "channel": channel}))
                    continue

                price = await self._last_price(symbol)
                if price <= 0:
                    reason = "行情不可用（取不到有效价），本轮跳过实盘兜底"
                    if self._skip_noted.get(key) != reason:
                        self._skip_noted[key] = reason
                        fired.append(self._add_event(
                            symbol, "price_unavailable", reason, qty=qty, ok=False,
                            detail={"runId": run.id, "channel": channel}))
                    continue

                highest = max(float(meta.get("high") or 0), price)
                holding_minutes = self._holding_minutes(
                    str(meta.get("opened_at") or ""), now)
                close_qty = min(qty, available)
                verdict = (await self._risk.decide(
                    [{"symbol": symbol, "qty": close_qty, "avg_cost": avg_cost,
                      "last_price": price, "highest_price": highest,
                      "holding_minutes": holding_minutes}],
                    self.rules, now=now.isoformat()))[0]
                reason = verdict["reason"]
                hit_rule = verdict["rule"]
                if not reason:
                    self._skip_noted.pop(key, None)
                    continue

                result = await runner.live_force_exit(
                    run.id, symbol, close_qty, price,
                    reason=f"[系统风控] {reason}")
                ok = bool(result.get("ok"))
                note = reason
                if ok:
                    self._skip_noted.pop(key, None)
                    committed[(channel, code)] = (
                        int(committed.get((channel, code), 0)) + close_qty)
                else:
                    # 失败同因去重：通道卡死时每 30 秒一条会刷满事件列表
                    note = f"{reason}；卖出失败：{result.get('reason', '')}"
                    self._skip_noted[key] = note
                fired.append(self._add_event(
                    symbol, hit_rule, note, qty=close_qty, price=price, ok=ok,
                    detail={"source": "auto", "runId": run.id,
                            "channel": channel}))
                if ok:
                    # 每实例每轮最多发一笔，剩余数量等成交对账后再判断
                    break
        return fired

    async def broker_available(self, runner: Any,
                               channel: str) -> dict[str, int] | None:
        """券商持仓快照 → ``{code: 可卖数量}``；读不到返回 None（调用方 fail-closed）。"""
        client = (getattr(runner, "fqgate_trade", None) if channel == "kktrade"
                  else getattr(runner, "trader", None))
        if client is None or not hasattr(client, "position"):
            return None
        try:
            result = await client.position()
        except Exception as exc:  # noqa: BLE001 - 只读快照失败不拖垮后台循环
            logger.warning("实盘持仓快照读取失败（%s）：%s", channel, exc)
            return None
        if not getattr(result, "ok", False):
            return None
        out: dict[str, int] = {}
        for row in _flatten_holdings(getattr(result, "data", None)):
            code = _code_of(row)
            if not code:
                continue
            available = _int_of(row, _AVAIL_QTY_KEYS)
            if available is None:
                # 没有「可用」字段时退回总持仓量：券商侧会按 T+1 自行拒单，
                # 至少不会因为没字段就完全放弃兜底。
                available = _int_of(row, _HOLD_QTY_KEYS)
            if available is None:
                continue
            out[code] = max(0, available)
        return out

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
