"""策略运行实例持久层（单机模式「运行策略」闭环）。

策略运行 = 已保存策略 × 运行模式（sim/live）× 交易通道 × 标的列表。
运行状态与事件落 sqlite，引擎重启后可恢复或至少可追溯。
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

__all__ = ["RunStore", "RunInstance"]


@dataclass
class RunInstance:
    """一条策略运行实例。"""
    id: str
    strategy_id: str
    strategy_name: str
    mode: str                    # sim | live
    channel: str                 # sim: paper；live: fqgate | guling
    symbols: list[str] = field(default_factory=list)
    # user=用户手填；strategy=策略自带；auto=留空自动选股（每日开盘扫描）
    symbols_source: str = "user"
    capital: float = 100_000.0
    tick_interval: int = 60      # 交易时段 tick 间隔（秒）
    status: str = "running"      # running | stopped | error
    # 运行阶段：trading=盯盘，waiting_open=非交易时段等待开盘
    phase: str = ""
    next_open_at: str = ""
    last_error: str = ""
    tick_count: int = 0
    last_tick_at: str = ""
    created_at: str = ""
    stopped_at: str = ""
    owner_scope: str = "GUEST"
    owner_id: str = ""
    # 执行账户（本机 accounts 的 slot，0=未指定）：回答"策略跑在哪个账户"
    account_slot: int = 0
    positions: dict[str, int] = field(default_factory=dict)  # run 内跟踪持仓
    # 持仓元数据（成本价/最高价/建仓时间）：止损止盈与持仓超时规则要用
    position_meta: dict[str, dict] = field(default_factory=dict)
    # 策略级风控状态（日内额度/信号数/冷却期）：随 run 持久化，重启后不重置
    risk_state: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "strategyId": self.strategy_id,
            "strategyName": self.strategy_name,
            "mode": self.mode,
            "channel": self.channel,
            "symbols": self.symbols,
            "symbolsSource": self.symbols_source,
            "capital": self.capital,
            "tickInterval": self.tick_interval,
            "status": self.status,
            "phase": self.phase,
            "nextOpenAt": self.next_open_at,
            "lastError": self.last_error,
            "tickCount": self.tick_count,
            "lastTickAt": self.last_tick_at,
            "createdAt": self.created_at,
            "stoppedAt": self.stopped_at,
            "ownerScope": self.owner_scope,
            "ownerId": self.owner_id,
            "accountSlot": self.account_slot,
            "positions": self.positions,
            "positionMeta": self.position_meta,
        }


_DDL = """
CREATE TABLE IF NOT EXISTS strategy_run (
    id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    strategy_name TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT '',
    symbols TEXT NOT NULL DEFAULT '[]',
    symbols_source TEXT NOT NULL DEFAULT 'user',
    capital REAL NOT NULL DEFAULT 100000.0,
    tick_interval INTEGER NOT NULL DEFAULT 60,
    status TEXT NOT NULL DEFAULT 'running',
    phase TEXT NOT NULL DEFAULT '',
    next_open_at TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    tick_count INTEGER NOT NULL DEFAULT 0,
    last_tick_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT '',
    stopped_at TEXT NOT NULL DEFAULT '',
    owner_scope TEXT NOT NULL DEFAULT 'GUEST',
    owner_id TEXT NOT NULL DEFAULT '',
    account_slot INTEGER NOT NULL DEFAULT 0,
    positions TEXT NOT NULL DEFAULT '{}',
    position_meta TEXT NOT NULL DEFAULT '{}',
    risk_state TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS run_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    symbol TEXT NOT NULL DEFAULT '',
    side TEXT NOT NULL DEFAULT '',
    qty INTEGER NOT NULL DEFAULT 0,
    price REAL NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_run_event_run ON run_event(run_id, id);
CREATE TABLE IF NOT EXISTS run_order (
    client_order_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    market TEXT NOT NULL DEFAULT 'USHA',
    side TEXT NOT NULL,
    qty INTEGER NOT NULL,
    price REAL NOT NULL DEFAULT 0,
    signal_date TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'submitted',
    filled_qty INTEGER NOT NULL DEFAULT 0,
    applied_qty INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_run_order_run ON run_order(run_id, status);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _row_to_order(row: sqlite3.Row) -> dict:
    try:
        detail = json.loads(row["detail"] or "{}")
    except (ValueError, TypeError):
        detail = {}
    return {
        "client_order_id": row["client_order_id"],
        "run_id": row["run_id"],
        "symbol": row["symbol"],
        "market": row["market"],
        "side": row["side"],
        "qty": int(row["qty"]),
        "price": float(row["price"]),
        "signal_date": row["signal_date"],
        "status": row["status"],
        "filled_qty": int(row["filled_qty"]),
        "applied_qty": int(row["applied_qty"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "detail": detail if isinstance(detail, dict) else {},
    }


def _json_dict(row: sqlite3.Row, column: str) -> dict:
    """读取 JSON 列；列缺失/内容损坏时回空 dict（老库迁移期不阻断）。"""
    if column not in row.keys():
        return {}
    try:
        value = json.loads(row[column] or "{}")
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


class RunStore:
    """strategy_run / run_event 表的读写。"""

    def __init__(self, db_path) -> None:
        self._db_path = str(db_path)
        with self._conn() as conn:
            conn.executescript(_DDL)
            # 老库没有 account_slot 列：CREATE TABLE IF NOT EXISTS 不会补，得显式迁移，
            # 否则升级后旧实例一读就 "no such column"
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(strategy_run)")}
            if "symbols_source" not in cols:
                conn.execute(
                    "ALTER TABLE strategy_run ADD COLUMN symbols_source TEXT NOT NULL DEFAULT 'user'")
            if "account_slot" not in cols:
                conn.execute(
                    "ALTER TABLE strategy_run ADD COLUMN account_slot INTEGER NOT NULL DEFAULT 0")
            if "position_meta" not in cols:
                conn.execute(
                    "ALTER TABLE strategy_run ADD COLUMN position_meta TEXT NOT NULL DEFAULT '{}'")
            if "risk_state" not in cols:
                conn.execute(
                    "ALTER TABLE strategy_run ADD COLUMN risk_state TEXT NOT NULL DEFAULT '{}'")
            if "phase" not in cols:
                conn.execute(
                    "ALTER TABLE strategy_run ADD COLUMN phase TEXT NOT NULL DEFAULT ''")
            if "next_open_at" not in cols:
                conn.execute(
                    "ALTER TABLE strategy_run ADD COLUMN next_open_at TEXT NOT NULL DEFAULT ''")

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _row_to_instance(row: sqlite3.Row) -> RunInstance:
        return RunInstance(
            id=row["id"],
            strategy_id=row["strategy_id"],
            strategy_name=row["strategy_name"],
            mode=row["mode"],
            channel=row["channel"],
            symbols=json.loads(row["symbols"] or "[]"),
            symbols_source=(row["symbols_source"]
                            if "symbols_source" in row.keys() else "user"),
            capital=float(row["capital"]),
            tick_interval=int(row["tick_interval"]),
            status=row["status"],
            phase=row["phase"] if "phase" in row.keys() else "",
            next_open_at=(row["next_open_at"]
                          if "next_open_at" in row.keys() else ""),
            last_error=row["last_error"],
            tick_count=int(row["tick_count"]),
            last_tick_at=row["last_tick_at"],
            created_at=row["created_at"],
            stopped_at=row["stopped_at"],
            owner_scope=row["owner_scope"],
            owner_id=row["owner_id"],
            account_slot=int(row["account_slot"]) if "account_slot" in row.keys() else 0,
            positions=json.loads(row["positions"] or "{}"),
            position_meta=_json_dict(row, "position_meta"),
            risk_state=_json_dict(row, "risk_state"),
        )

    def create(self, run: RunInstance) -> RunInstance:
        run.created_at = run.created_at or _now()
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO strategy_run
                   (id, strategy_id, strategy_name, mode, channel, symbols,
                    symbols_source, capital, tick_interval, status, phase,
                    next_open_at, last_error, tick_count, last_tick_at,
                    created_at, stopped_at, owner_scope, owner_id, account_slot,
                    positions, position_meta, risk_state)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run.id, run.strategy_id, run.strategy_name, run.mode,
                 run.channel, json.dumps(run.symbols, ensure_ascii=False),
                 run.symbols_source or "user",
                 run.capital, run.tick_interval, run.status, run.phase,
                 run.next_open_at, run.last_error, run.tick_count,
                 run.last_tick_at, run.created_at, run.stopped_at,
                 run.owner_scope, run.owner_id, int(run.account_slot or 0),
                 json.dumps(run.positions, ensure_ascii=False),
                 json.dumps(run.position_meta, ensure_ascii=False),
                 json.dumps(run.risk_state, ensure_ascii=False)))
        return run

    def get(self, run_id: str) -> RunInstance | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM strategy_run WHERE id=?", (run_id,)).fetchone()
        return self._row_to_instance(row) if row else None

    def list(self, *, owner_scope: str = "", owner_id: str = "",
             status: str = "") -> list[RunInstance]:
        sql = "SELECT * FROM strategy_run WHERE 1=1"
        params: list = []
        if owner_scope:
            sql += " AND owner_scope=?"
            params.append(owner_scope)
        if owner_scope == "PERSON" and owner_id:
            sql += " AND owner_id=?"
            params.append(owner_id)
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY created_at DESC"
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_instance(r) for r in rows]

    def update_status(self, run_id: str, status: str,
                      last_error: str = "") -> None:
        stopped_at = _now() if status in ("stopped", "error") else ""
        with self._conn() as conn:
            conn.execute(
                """UPDATE strategy_run SET status=?, last_error=?,
                   stopped_at=CASE WHEN ?<>'' THEN ? ELSE stopped_at END
                   WHERE id=?""",
                (status, last_error, stopped_at, stopped_at, run_id))

    def update_phase(self, run_id: str, phase: str,
                     next_open_at: str = "") -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE strategy_run SET phase=?, next_open_at=? WHERE id=?",
                (phase, next_open_at, run_id))

    def update_symbols(self, run_id: str, symbols: list[str]) -> None:
        """自动选股每天改写标的列表：只动 symbols，不碰运行阶段/持仓。"""
        with self._conn() as conn:
            conn.execute(
                "UPDATE strategy_run SET symbols=? WHERE id=?",
                (json.dumps(list(symbols), ensure_ascii=False), run_id))

    # --- 实盘委托台账（提交 ≠ 成交，成交确认后才更新持仓/建议） ---------------

    def create_order(self, client_order_id: str, run_id: str, symbol: str,
                     market: str, side: str, qty: int, price: float,
                     signal_date: str, detail: dict | None = None) -> None:
        now = _now()
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO run_order
                   (client_order_id, run_id, symbol, market, side, qty, price,
                    signal_date, status, filled_qty, applied_qty, created_at,
                    updated_at, detail)
                   VALUES (?,?,?,?,?,?,?,?, 'submitted', 0, 0, ?, ?, ?)""",
                (client_order_id, run_id, symbol, market, side, int(qty),
                 float(price), signal_date, now, now,
                 json.dumps(detail or {}, ensure_ascii=False)))

    def list_open_orders(self, run_id: str) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT * FROM run_order
                   WHERE run_id=? AND status IN ('submitted','partial','unknown')
                   ORDER BY created_at""", (run_id,)).fetchall()
        return [_row_to_order(r) for r in rows]

    def list_orders(self, run_ids: list[str], *,
                    since: str = "") -> list[dict]:
        """按运行实例批量取委托（跨 run 汇总用；净值/委托分布都走这里）。

        ``since`` 是 ``YYYY-MM-DD`` 或完整时间戳，按 ``created_at`` 前缀比较，
        调用方自己决定窗口（成交/废单都在内，是否过滤由调用方判 ``filled_qty``）。
        """
        ids = [str(r) for r in run_ids if str(r)]
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        sql = f"SELECT * FROM run_order WHERE run_id IN ({placeholders})"
        params: list = list(ids)
        if since:
            sql += " AND created_at >= ?"
            params.append(since)
        sql += " ORDER BY created_at"
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_order(r) for r in rows]

    def update_order(self, client_order_id: str, *, status: str | None = None,
                     filled_qty: int | None = None,
                     applied_qty: int | None = None,
                     detail: dict | None = None) -> None:
        fields: list[str] = ["updated_at=?"]
        params: list = [_now()]
        if status is not None:
            fields.append("status=?")
            params.append(status)
        if filled_qty is not None:
            fields.append("filled_qty=?")
            params.append(int(filled_qty))
        if applied_qty is not None:
            fields.append("applied_qty=?")
            params.append(int(applied_qty))
        if detail is not None:
            fields.append("detail=?")
            params.append(json.dumps(detail, ensure_ascii=False))
        params.append(client_order_id)
        with self._conn() as conn:
            conn.execute(
                f"UPDATE run_order SET {', '.join(fields)} "
                "WHERE client_order_id=?", params)

    def mark_tick(self, run_id: str) -> None:
        with self._conn() as conn:
            conn.execute(
                """UPDATE strategy_run SET tick_count=tick_count+1,
                   last_tick_at=? WHERE id=?""", (_now(), run_id))

    def save_positions(self, run_id: str, positions: dict[str, int]) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE strategy_run SET positions=? WHERE id=?",
                (json.dumps(positions, ensure_ascii=False), run_id))

    def save_position_meta(self, run_id: str,
                           meta: dict[str, dict]) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE strategy_run SET position_meta=? WHERE id=?",
                (json.dumps(meta, ensure_ascii=False), run_id))

    def save_risk_state(self, run_id: str, state: dict) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE strategy_run SET risk_state=? WHERE id=?",
                (json.dumps(state, ensure_ascii=False), run_id))

    def delete(self, run_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM strategy_run WHERE id=?", (run_id,))
            conn.execute("DELETE FROM run_event WHERE run_id=?", (run_id,))
            conn.execute("DELETE FROM run_order WHERE run_id=?", (run_id,))
            return cur.rowcount > 0

    # --- 事件 ---------------------------------------------------------------

    def add_event(self, run_id: str, kind: str, *, symbol: str = "",
                  side: str = "", qty: int = 0, price: float = 0.0,
                  detail: dict | str | None = None) -> None:
        if isinstance(detail, (dict, list)):
            detail = json.dumps(detail, ensure_ascii=False)
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO run_event (run_id, ts, kind, symbol, side,
                   qty, price, detail) VALUES (?,?,?,?,?,?,?,?)""",
                (run_id, _now(), kind, symbol, side, qty, price,
                 str(detail or "")))

    def list_events(self, run_id: str, limit: int = 50,
                    kind: str = "") -> list[dict]:
        sql = "SELECT * FROM run_event WHERE run_id=?"
        params: list = [run_id]
        if kind:
            sql += " AND kind=?"
            params.append(kind)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [{
            "id": r["id"], "ts": r["ts"], "kind": r["kind"],
            "symbol": r["symbol"], "side": r["side"],
            "qty": int(r["qty"]), "price": float(r["price"]),
            "detail": r["detail"],
        } for r in rows]

    def latest_signal_date(self, run_id: str, symbol: str) -> str:
        """该 run×标的最近一次信号对应的 K 线日期（detail.signalDate），用于同日去重。"""
        with self._conn() as conn:
            row = conn.execute(
                """SELECT detail FROM run_event
                   WHERE run_id=? AND symbol=? AND kind='signal'
                   ORDER BY id DESC LIMIT 1""", (run_id, symbol)).fetchone()
        if not row:
            return ""
        try:
            return str(json.loads(row["detail"]).get("signalDate", ""))
        except (ValueError, AttributeError):
            return ""
