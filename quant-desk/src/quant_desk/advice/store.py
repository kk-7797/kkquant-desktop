"""建议台账存储层（sqlite3，标准库零新依赖）。

三张表：advice（建议主表）、advice_outcome（T+N 结算）、alert（告警）。
与现有 ``risk_state.json`` 同目录（``QD_DATA_DIR/quant_desk.sqlite3``）。

同步 API——service 层用 ``asyncio.to_thread`` 包装，避免阻塞事件循环。
"""
from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .models import Advice, AdviceCreate, AdviceOutcome, AdviceStats, Alert, AlertCreate

logger = logging.getLogger(__name__)

__all__ = ["AdviceStore"]


_SCHEMA = """
CREATE TABLE IF NOT EXISTS advice (
    id                TEXT PRIMARY KEY,
    created_at        TEXT NOT NULL,
    trade_date        TEXT NOT NULL,
    symbol            TEXT NOT NULL,
    market            TEXT NOT NULL,
    side              TEXT NOT NULL,
    qty               INTEGER NOT NULL,
    price_ref         REAL,
    stop_loss         REAL,
    position_pct      REAL,
    thesis            TEXT,
    confidence        TEXT,
    evidence_json     TEXT,
    status            TEXT NOT NULL,
    decided_at        TEXT,
    reject_reason     TEXT,
    order_client_id   TEXT,
    source            TEXT NOT NULL,
    owner_scope       TEXT NOT NULL DEFAULT 'GUEST',
    owner_id          TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS advice_outcome (
    advice_id         TEXT PRIMARY KEY REFERENCES advice(id),
    settle_date       TEXT NOT NULL,
    horizon_days      INTEGER NOT NULL,
    price_at_settle   REAL NOT NULL,
    pnl_pct           REAL NOT NULL,
    hit_stop          INTEGER NOT NULL,
    outcome           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alert (
    id                TEXT PRIMARY KEY,
    rule_id           TEXT NOT NULL,
    symbol            TEXT,
    level             TEXT NOT NULL,
    triggered_at      TEXT NOT NULL,
    trigger_value     TEXT,
    message           TEXT NOT NULL,
    delivered_channels TEXT,
    ack_at            TEXT
);

CREATE TABLE IF NOT EXISTS strategy_signal (
    id                TEXT PRIMARY KEY,
    strategy_id       TEXT NOT NULL,
    advice_id         TEXT,
    symbol            TEXT NOT NULL,
    market            TEXT NOT NULL,
    side              TEXT NOT NULL,
    qty               INTEGER NOT NULL,
    price_ref         REAL,
    stop_loss         REAL,
    reason            TEXT,
    conflict_status   TEXT NOT NULL DEFAULT 'pending',
    conflict_with     TEXT,
    is_paper          INTEGER NOT NULL DEFAULT 0,
    account_slot      INTEGER NOT NULL DEFAULT 0,
    account_name      TEXT NOT NULL DEFAULT '',
    fill_price        REAL,
    amount            REAL,
    commission        REAL,
    stamp_duty        REAL,
    transfer_fee      REAL,
    total_fee         REAL,
    fee_source        TEXT NOT NULL DEFAULT '',
    fee_profile_json  TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    owner_scope       TEXT NOT NULL DEFAULT 'GUEST',
    owner_id          TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_advice_date ON advice(trade_date);
CREATE INDEX IF NOT EXISTS idx_advice_symbol_status ON advice(symbol, status);
CREATE INDEX IF NOT EXISTS idx_advice_status ON advice(status);
CREATE INDEX IF NOT EXISTS idx_alert_rule_symbol ON alert(rule_id, symbol, triggered_at);
CREATE INDEX IF NOT EXISTS idx_alert_triggered ON alert(triggered_at);
CREATE INDEX IF NOT EXISTS idx_signal_strategy ON strategy_signal(strategy_id, created_at);
CREATE INDEX IF NOT EXISTS idx_signal_symbol_status ON strategy_signal(symbol, conflict_status);
"""


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _owner_clause(owner_scope: str | None, owner_id: str | None,
                  *, prefix: str = "") -> tuple[str, list[Any]]:
    """归属过滤片段（advice 与 strategy_signal 共用）。

    为什么不是"只按 owner_scope"：P2 前这两张表只有 ``owner_scope``，同一个 sqlite
    里所有登录账号的建议/信号都落在同一批 ``PERSON`` 行上——A 登录后能看到 B 的
    建议，冲突检测也会拿 B 的信号来裁决 A 的。补 ``owner_id`` 后新写入的行一律带
    账号 id，按 id 过滤。

    为什么要留 ``owner_id=''`` 这个口子：迁移前写下的 ``PERSON`` 行没有 id（那时的
    数据模型根本没有这个字段），严格按 id 过滤会让老用户"在线模式的建议全不见了"。
    所以对 ``PERSON`` 是 ``owner_id = ? OR owner_id = ''``——只把"无主的迁移前历史行"
    继续保持原状可见（它们本来就只有这台机器上的账号看得到），新行不会再出现无主。
    """
    if not owner_scope:
        return "", []
    if owner_scope != "PERSON" or not owner_id:
        return f" AND {prefix}owner_scope = ?", [owner_scope]
    return (
        f" AND {prefix}owner_scope = ? AND ({prefix}owner_id = ? OR {prefix}owner_id = '')",
        [owner_scope, owner_id],
    )


class AdviceStore:
    """建议台账存储。线程安全（check_same_thread=False，单进程 uvicorn 场景）。"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()
        # 变更钩子（由 app.py 接上 BusinessSyncBridge）：写完一行后把快照交给
        # 同步桥入 outbox。Store 不认识"云"，也不该认识——否则存储层会耦成一个网。
        # 钩子异常一律吞掉：同步是旁路，绝不能因为入队失败让建议/预警写不进去。
        self.on_change: Any = None

    def _emit(self, table: str, op: str, row_ids: list[str]) -> None:
        if self.on_change is None or not row_ids:
            return
        for row_id in row_ids:
            try:
                row = self._conn.execute(
                    f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
                if row is None:
                    continue
                self.on_change(table, op, dict(row))
            except Exception as exc:   # noqa: BLE001 - 同步旁路，不影响主写
                logger.warning("同步钩子失败（%s/%s/%s）：%s", table, op, row_id, exc)

    def close(self) -> None:
        self._conn.close()

    # --- advice -----------------------------------------------------------

    def create(self, req: AdviceCreate, *,
               owner_scope: str = "GUEST", owner_id: str = "") -> Advice:
        aid = f"adv-{uuid.uuid4().hex[:12]}"
        now = _now_iso()
        today = _today()
        evidence_json = json.dumps(req.evidence, ensure_ascii=False)
        self._conn.execute(
            "INSERT INTO advice (id, created_at, trade_date, symbol, market, side, "
            "qty, price_ref, stop_loss, position_pct, thesis, confidence, "
            "evidence_json, status, source, owner_scope, owner_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, now, today, req.symbol, req.market, req.side, req.qty,
             req.price_ref, req.stop_loss, req.position_pct, req.thesis,
             req.confidence, evidence_json, "proposed", req.source, owner_scope,
             owner_id))
        self._conn.commit()
        self._emit("advice", "upsert", [aid])
        return self.get(aid)  # type: ignore[return-value]

    def get(self, advice_id: str) -> Advice | None:
        row = self._conn.execute(
            "SELECT * FROM advice WHERE id=?", (advice_id,)).fetchone()
        return _row_to_advice(row) if row else None

    def list(self, *, date: str | None = None,
             date_from: str | None = None,
             date_to: str | None = None,
             status: str | None = None,
             symbol: str | None = None, reject_reason: str | None = None,
             limit: int = 200,
             owner_scope: str | None = None,
             owner_id: str | None = None) -> list[Advice]:
        sql = "SELECT * FROM advice WHERE 1=1"
        params: list[Any] = []
        if date:
            sql += " AND trade_date=?"
            params.append(date)
        if date_from:
            sql += " AND trade_date>=?"
            params.append(date_from)
        if date_to:
            sql += " AND trade_date<=?"
            params.append(date_to)
        if status:
            sql += " AND status=?"
            params.append(status)
        if symbol:
            sql += " AND symbol=?"
            params.append(symbol)
        if reject_reason:
            sql += " AND reject_reason=?"
            params.append(reject_reason)
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        sql += owner_sql
        params.extend(owner_params)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [_row_to_advice(r) for r in rows]

    def update_status(self, advice_id: str, status: str,
                      decided_at: str | None = None,
                      order_client_id: str | None = None,
                      reject_reason: str | None = None,
                      owner_scope: str | None = None,
                      owner_id: str | None = None) -> bool:
        fields = ["status=?"]
        params: list[Any] = [status]
        if decided_at is not None:
            fields.append("decided_at=?")
            params.append(decided_at)
        if order_client_id is not None:
            fields.append("order_client_id=?")
            params.append(order_client_id)
        if reject_reason is not None:
            fields.append("reject_reason=?")
            params.append(reject_reason)
        params.append(advice_id)
        sql = f"UPDATE advice SET {', '.join(fields)} WHERE id=?"
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        sql += owner_sql
        params.extend(owner_params)
        cur = self._conn.execute(sql, params)
        self._conn.commit()
        changed = cur.rowcount > 0
        # 状态流转（approve/reject/execute/expired）也要上云：手机端看到的就是这一列
        if changed:
            self._emit("advice", "upsert", [str(advice_id)])
        return changed

    def expire_stale(self, owner_scope: str | None = None,
                     owner_id: str | None = None) -> int:
        """把 proposed 超过 T+1 收盘的建议标记为 expired。返回过期条数。"""
        today = _today()
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        where = " WHERE status='proposed' AND trade_date < ?" + owner_sql
        params: list[Any] = [today, *owner_params]
        # 先捞 id 再改：批量 UPDATE 拿不到"改了哪几行"，而过期同样是一次状态变更，
        # 手机端不该继续显示一条早已过期的建议。
        ids = [r["id"] for r in
               self._conn.execute("SELECT id FROM advice" + where, params).fetchall()]
        cur = self._conn.execute("UPDATE advice SET status='expired'" + where, params)
        self._conn.commit()
        self._emit("advice", "upsert", ids)
        return cur.rowcount

    # --- outcome ----------------------------------------------------------

    def save_outcome(self, outcome: AdviceOutcome) -> bool:
        cur = self._conn.execute(
            "INSERT OR REPLACE INTO advice_outcome "
            "(advice_id, settle_date, horizon_days, price_at_settle, pnl_pct, "
            "hit_stop, outcome) VALUES (?,?,?,?,?,?,?)",
            (outcome.advice_id, outcome.settle_date, outcome.horizon_days,
             outcome.price_at_settle, outcome.pnl_pct,
             int(outcome.hit_stop), outcome.outcome))
        self._conn.commit()
        return cur.rowcount > 0

    def get_outcome(self, advice_id: str) -> AdviceOutcome | None:
        row = self._conn.execute(
            "SELECT * FROM advice_outcome WHERE advice_id=?",
            (advice_id,)).fetchone()
        if not row:
            return None
        return AdviceOutcome(
            advice_id=row["advice_id"], settle_date=row["settle_date"],
            horizon_days=row["horizon_days"],
            price_at_settle=row["price_at_settle"],
            pnl_pct=row["pnl_pct"], hit_stop=bool(row["hit_stop"]),
            outcome=row["outcome"])

    def outcomes_map(self, advice_ids: list[str]) -> dict[str, AdviceOutcome]:
        """一次查出多条建议的结算结果（台账列表用，避免逐条查库）。"""
        if not advice_ids:
            return {}
        placeholders = ",".join("?" for _ in advice_ids)
        rows = self._conn.execute(
            f"SELECT * FROM advice_outcome WHERE advice_id IN ({placeholders})",
            list(advice_ids)).fetchall()
        return {r["advice_id"]: AdviceOutcome(
            advice_id=r["advice_id"], settle_date=r["settle_date"],
            horizon_days=r["horizon_days"],
            price_at_settle=r["price_at_settle"],
            pnl_pct=r["pnl_pct"], hit_stop=bool(r["hit_stop"]),
            outcome=r["outcome"]) for r in rows}

    def list_outcomes(self, *, date_from: str | None = None,
                      date_to: str | None = None) -> list[AdviceOutcome]:
        sql = "SELECT * FROM advice_outcome WHERE 1=1"
        params: list[Any] = []
        if date_from:
            sql += " AND settle_date >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND settle_date <= ?"
            params.append(date_to)
        rows = self._conn.execute(sql + " ORDER BY settle_date DESC", params).fetchall()
        return [AdviceOutcome(
            advice_id=r["advice_id"], settle_date=r["settle_date"],
            horizon_days=r["horizon_days"], price_at_settle=r["price_at_settle"],
            pnl_pct=r["pnl_pct"], hit_stop=bool(r["hit_stop"]),
            outcome=r["outcome"]) for r in rows]

    # --- alert ------------------------------------------------------------

    def create_alert(self, req: AlertCreate) -> Alert:
        aid = f"alt-{uuid.uuid4().hex[:12]}"
        now = _now_iso()
        # 巡检每 30s 一轮，掉线类规则会一直命中：同规则+同标的+同级别的
        # 未确认告警在 5 分钟内只保留一行，避免台账被“同规则重复 N 次”的
        # 噪声淹没。确认后再触发才写新行。
        cutoff = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
        dup = self._conn.execute(
            "SELECT id FROM alert WHERE rule_id=? AND COALESCE(symbol,'')=COALESCE(?,'') "
            "AND level=? AND ack_at IS NULL AND triggered_at>=? "
            "ORDER BY triggered_at DESC LIMIT 1",
            (req.rule_id, req.symbol, req.level, cutoff)).fetchone()
        if dup is not None:
            self._conn.execute(
                "UPDATE alert SET triggered_at=?, trigger_value=?, message=? WHERE id=?",
                (now, req.trigger_value, req.message, dup["id"]))
            self._conn.commit()
            return self.get_alert(dup["id"])  # type: ignore[return-value]
        self._conn.execute(
            "INSERT INTO alert (id, rule_id, symbol, level, triggered_at, "
            "trigger_value, message, delivered_channels) VALUES (?,?,?,?,?,?,?,?)",
            (aid, req.rule_id, req.symbol, req.level, now,
             req.trigger_value, req.message, req.delivered_channels))
        self._conn.commit()
        row = self._conn.execute(
            "SELECT * FROM alert WHERE id=?", (aid,)).fetchone()
        return _row_to_alert(row)  # type: ignore[arg-type]

    def get_alert(self, alert_id: str) -> Alert | None:
        """按 id 取单条告警（W6-3 追溯用；不存在返回 None，不抛）。"""
        row = self._conn.execute(
            "SELECT * FROM alert WHERE id=?", (alert_id,)).fetchone()
        return _row_to_alert(row) if row is not None else None  # type: ignore[arg-type]

    def list_alerts(self, *, date: str | None = None, level: str | None = None,
                    acked: bool | None = None, limit: int = 100) -> list[Alert]:
        sql = "SELECT * FROM alert WHERE 1=1"
        params: list[Any] = []
        if date:
            sql += " AND date(triggered_at)=?"
            params.append(date)
        if level:
            sql += " AND level=?"
            params.append(level)
        if acked is not None:
            sql += " AND ack_at IS " + ("NOT NULL" if acked else "NULL")
        rows = self._conn.execute(
            sql + " ORDER BY triggered_at DESC LIMIT ?", (*params, limit)).fetchall()
        return [_row_to_alert(r) for r in rows]

    def ack_alert(self, alert_id: str) -> bool:
        cur = self._conn.execute(
            "UPDATE alert SET ack_at=? WHERE id=?", (_now_iso(), alert_id))
        self._conn.commit()
        return cur.rowcount > 0

    def ack_alerts_group(self, *, rule_id: str, symbol: str | None = None,
                         level: str | None = None) -> int:
        """确认同一折叠组（rule_id + 标的 + 级别）的全部未确认告警。

        列表接口把同规则的重复触发折叠成"一个事件"，但确认按钮只带最新那条的
        id。只 ack 单条的话，组里剩下的历史行仍是 ``ack_at IS NULL``，
        ``acked=false`` 的轮询会把同一个折叠事件又取回来——用户按了确认，
        横幅和红点却永远消不掉。
        """
        sql = ("UPDATE alert SET ack_at=? WHERE ack_at IS NULL "
               "AND rule_id=? AND COALESCE(symbol,'')=COALESCE(?,'')")
        params: list[Any] = [_now_iso(), rule_id, symbol]
        if level:
            sql += " AND level=?"
            params.append(level)
        cur = self._conn.execute(sql, params)
        self._conn.commit()
        return cur.rowcount

    def ack_all_alerts(self, *, before: str | None = None) -> int:
        """批量确认历史告警（"一次性归档"）。

        只改 ack_at、不删记录：用户还能回看当时发生了什么，但未确认计数归零，
        不会因为几天前的一次掉线一直挂着红点。``before`` 给定时只归档该时间之前的。
        """
        now = _now_iso()
        if before:
            cur = self._conn.execute(
                "UPDATE alert SET ack_at=? WHERE ack_at IS NULL AND triggered_at<?",
                (now, before))
        else:
            cur = self._conn.execute(
                "UPDATE alert SET ack_at=? WHERE ack_at IS NULL", (now,))
        self._conn.commit()
        return cur.rowcount

    # --- strategy_signal --------------------------------------------------

    def create_signal(self, strategy_id: str, symbol: str, market: str,
                      side: str, qty: int, price_ref: float | None,
                      stop_loss: float | None, reason: str,
                      is_paper: bool,
                      owner_scope: str = "GUEST",
                      owner_id: str = "",
                      *,
                      account_slot: int = 0,
                      account_name: str = "",
                      fill_price: float | None = None,
                      amount: float | None = None,
                      commission: float | None = None,
                      stamp_duty: float | None = None,
                      transfer_fee: float | None = None,
                      total_fee: float | None = None,
                      fee_source: str = "",
                      fee_profile: dict[str, float] | None = None) -> str:
        sid = f"sig-{uuid.uuid4().hex[:12]}"
        self._conn.execute(
            "INSERT INTO strategy_signal "
            "(id,strategy_id,symbol,market,side,qty,price_ref,stop_loss,"
            "reason,conflict_status,is_paper,created_at,owner_scope,owner_id,"
            "account_slot,account_name,fill_price,amount,commission,stamp_duty,"
            "transfer_fee,total_fee,fee_source,fee_profile_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, strategy_id, symbol, market, side, qty, price_ref,
             stop_loss, reason, "pending", int(is_paper), _now_iso(),
             owner_scope, owner_id, int(account_slot or 0), account_name or "",
             fill_price, amount, commission, stamp_duty, transfer_fee,
             total_fee, fee_source or "",
             json.dumps(fee_profile, ensure_ascii=False) if fee_profile else ""))
        self._conn.commit()
        return sid

    def get_signal(self, signal_id: str, *,
                   owner_scope: str | None = None,
                   owner_id: str | None = None):
        # 安全修复(P1)：读取信号必须支持归属过滤，避免 A 按 id 读到 B 的信号。
        # 默认 None 保持内部调用兼容；用户入口（resolve_conflict）一律显式传 owner。
        sql = "SELECT * FROM strategy_signal WHERE id=?"
        params: list[Any] = [signal_id]
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        sql += owner_sql
        params.extend(owner_params)
        row = self._conn.execute(sql, params).fetchone()
        return _row_to_signal(row) if row else None

    def list_signals(self, *, strategy_id: str | None = None,
                     symbol: str | None = None,
                     conflict_status: str | None = None,
                     is_paper: bool | None = None,
                     owner_scope: str | None = None,
                     owner_id: str | None = None):
        sql = "SELECT * FROM strategy_signal WHERE 1=1"
        params: list[Any] = []
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        sql += owner_sql
        params.extend(owner_params)
        if strategy_id:
            sql += " AND strategy_id=?"
            params.append(strategy_id)
        if symbol:
            sql += " AND symbol=?"
            params.append(symbol)
        if conflict_status:
            sql += " AND conflict_status=?"
            params.append(conflict_status)
        if is_paper is not None:
            sql += " AND is_paper=?"
            params.append(int(is_paper))
        rows = self._conn.execute(
            sql + " ORDER BY created_at DESC", params).fetchall()
        return [_row_to_signal(r) for r in rows]

    # 允许被 update_signal 改写的列白名单（安全加固：列名来自 **fields，禁止拼接任意标识符）
    _SIGNAL_UPDATABLE = frozenset({
        "conflict_status", "conflict_with", "advice_id", "reason",
    })

    def update_signal(self, signal_id: str, *,
                      owner_scope: str | None = None,
                      owner_id: str | None = None,
                      **fields) -> bool:
        if not fields:
            return False
        # 列名白名单校验，杜绝 f-string 拼接任意标识符的注入面
        illegal = set(fields) - self._SIGNAL_UPDATABLE
        if illegal:
            raise ValueError(f"update_signal 拒绝改写非白名单列: {sorted(illegal)}")
        set_clause = ", ".join(f"{k}=?" for k in fields)
        params: list[Any] = list(fields.values())
        sql = f"UPDATE strategy_signal SET {set_clause} WHERE id=?"
        params.append(signal_id)
        # 安全修复(P1)：归属过滤，A 不得改写 B 的信号
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        sql += owner_sql
        params.extend(owner_params)
        cur = self._conn.execute(sql, params)
        self._conn.commit()
        return cur.rowcount > 0

    def find_active_signals(self, symbol: str, is_paper: bool = False,
                            owner_scope: str | None = None,
                            owner_id: str | None = None):
        """查找同一标的的活跃信号（pending + 今日 converted），用于冲突检测。

        已转建议的同向信号仍代表对该标的的持仓/意愿，反向信号需与之冲突。

        owner_scope 必须参与过滤：游客态与登录态共库，跨态做冲突合并/反向判定
        会拿别人的信号来裁决自己的建议。
        """
        today = _today()
        sql = ("SELECT * FROM strategy_signal WHERE symbol=? AND is_paper=? "
               "AND (conflict_status='pending' "
               "OR (conflict_status='converted' AND date(created_at)=?))")
        params: list[Any] = [symbol, int(is_paper), today]
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        sql += owner_sql
        params.extend(owner_params)
        rows = self._conn.execute(sql, params).fetchall()
        return [_row_to_signal(r) for r in rows]

    # --- stats ------------------------------------------------------------

    def stats(self, *, date_from: str, date_to: str,
              owner_scope: str | None = None,
              owner_id: str | None = None) -> AdviceStats:
        sql = ("SELECT status, COUNT(*) as n FROM advice "
               "WHERE trade_date BETWEEN ? AND ?")
        params: list[Any] = [date_from, date_to]
        owner_sql, owner_params = _owner_clause(owner_scope, owner_id)
        sql += owner_sql
        params.extend(owner_params)
        sql += " GROUP BY status"
        rows = self._conn.execute(sql, params).fetchall()
        counts = {r["status"]: r["n"] for r in rows}
        total = sum(counts.values())
        accepted = counts.get("accepted", 0) + counts.get("executed", 0)
        rejected = counts.get("rejected", 0)
        expired = counts.get("expired", 0)
        executed = counts.get("executed", 0)

        outcome_sql = ("SELECT o.pnl_pct, o.outcome FROM advice_outcome o "
                       "JOIN advice a ON o.advice_id = a.id "
                       "WHERE a.trade_date BETWEEN ? AND ? AND a.status = 'executed'")
        outcome_params: list[Any] = [date_from, date_to]
        owner_sql, owner_params = _owner_clause(
            owner_scope, owner_id, prefix="a.")
        outcome_sql += owner_sql
        outcome_params.extend(owner_params)
        outcome_rows = self._conn.execute(outcome_sql, outcome_params).fetchall()
        settled = len(outcome_rows)
        wins = sum(1 for r in outcome_rows if r["outcome"] == "win")
        avg_pnl = (sum(r["pnl_pct"] for r in outcome_rows) / settled
                   if settled else 0.0)

        return AdviceStats(
            period=f"{date_from}~{date_to}", total=total,
            accepted=accepted, rejected=rejected, executed=executed,
            expired=expired, settled=settled,
            win_rate=round(wins / settled * 100, 2) if settled else 0.0,
            avg_pnl_pct=round(avg_pnl, 4),
            accept_rate=round(accepted / total * 100, 2) if total else 0.0)


def _row_to_advice(row: sqlite3.Row) -> Advice:
    evidence = {}
    raw = row["evidence_json"]
    if raw:
        try:
            evidence = json.loads(raw)
        except (ValueError, TypeError):
            evidence = {}
    return Advice(
        id=row["id"], created_at=row["created_at"], trade_date=row["trade_date"],
        symbol=row["symbol"], market=row["market"], side=row["side"],
        qty=row["qty"], price_ref=row["price_ref"], stop_loss=row["stop_loss"],
        position_pct=row["position_pct"], thesis=row["thesis"] or "",
        confidence=row["confidence"] or "medium", evidence=evidence,
        status=row["status"], decided_at=row["decided_at"],
        reject_reason=row["reject_reason"],
        order_client_id=row["order_client_id"], source=row["source"])


def _row_to_alert(row: sqlite3.Row) -> Alert:
    return Alert(
        id=row["id"], rule_id=row["rule_id"], symbol=row["symbol"],
        level=row["level"], triggered_at=row["triggered_at"],
        trigger_value=row["trigger_value"] or "",
        message=row["message"], delivered_channels=row["delivered_channels"] or "",
        ack_at=row["ack_at"])


def _row_to_signal(row: sqlite3.Row):
    from .signal_models import StrategySignal
    keys = row.keys()
    profile: dict[str, float] | None = None
    raw_profile = row["fee_profile_json"] if "fee_profile_json" in keys else ""
    if raw_profile:
        try:
            parsed = json.loads(raw_profile)
            if isinstance(parsed, dict):
                profile = {k: float(v) for k, v in parsed.items()
                           if isinstance(v, (int, float))}
        except (TypeError, ValueError, json.JSONDecodeError):
            profile = None
    return StrategySignal(
        id=row["id"], strategy_id=row["strategy_id"],
        advice_id=row["advice_id"], symbol=row["symbol"],
        market=row["market"], side=row["side"], qty=row["qty"],
        price_ref=row["price_ref"], stop_loss=row["stop_loss"],
        reason=row["reason"] or "", conflict_status=row["conflict_status"],
        conflict_with=row["conflict_with"],
        is_paper=bool(row["is_paper"]),
        account_slot=int(row["account_slot"]) if "account_slot" in keys else 0,
        account_name=(row["account_name"] or "") if "account_name" in keys else "",
        fill_price=row["fill_price"] if "fill_price" in keys else None,
        amount=row["amount"] if "amount" in keys else None,
        commission=row["commission"] if "commission" in keys else None,
        stamp_duty=row["stamp_duty"] if "stamp_duty" in keys else None,
        transfer_fee=row["transfer_fee"] if "transfer_fee" in keys else None,
        total_fee=row["total_fee"] if "total_fee" in keys else None,
        fee_source=(row["fee_source"] or "") if "fee_source" in keys else "",
        fee_profile=profile,
        created_at=row["created_at"])
