"""T22：游客数据显式导入登录态（GUEST → PERSON）。

口径（来自三模块实施文档 T22）：

- **首次登录不自动导入**：只提供预览，必须带 ``confirm=true`` 才真的复制；
- **导入是复制，不是搬家**：GUEST 行原样保留，退出登录后数据仍在；
- **两态互不覆盖**：PERSON 库已有的行一条都不动，只追加新行；
- 同一账号只导入一次，重复调用返回 ``already_adopted``，不再产生重复数据。

表以 ``owner_scope`` 隔离；``strategy`` 还要写 ``owner_id``。advice 的结算行、
策略的历史版本、信号都跟着各自的主行一起复制，并把外键改指到新 id。
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

__all__ = ["preview_guest_data", "adopt_guest_data", "AdoptError"]

_ADOPTION_TABLE = """
CREATE TABLE IF NOT EXISTS guest_adoption (
    person_id   TEXT PRIMARY KEY,
    adopted_at  TEXT NOT NULL,
    detail_json TEXT NOT NULL
)
"""


class AdoptError(Exception):
    """导入前置条件不满足（未确认 / 不是登录态 / 已有导入记录）。"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(_ADOPTION_TABLE)
    return conn


def _count(conn: sqlite3.Connection, sql: str) -> int:
    return int(conn.execute(sql).fetchone()[0])


def _adoption_record(conn: sqlite3.Connection, person_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT adopted_at, detail_json FROM guest_adoption WHERE person_id = ?",
        (person_id,),
    ).fetchone()
    if not row:
        return None
    try:
        detail = json.loads(row["detail_json"])
    except (TypeError, ValueError):
        detail = {}
    return {"adopted_at": row["adopted_at"], "detail": detail}


def _guest_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """游客行数量。voice 口径：只数真正会参与界面展示的实体。"""
    counts = {
        "strategies": _count(conn, "SELECT count(*) FROM strategy WHERE owner_scope='GUEST'"),
        "backtests": _count(conn, "SELECT count(*) FROM strategy_backtest WHERE owner_scope='GUEST'"),
        "memories": _count(conn, "SELECT count(*) FROM memory WHERE owner_scope='GUEST'"),
        "advices": _count(conn, "SELECT count(*) FROM advice WHERE owner_scope='GUEST'"),
        "signals": _count(conn, "SELECT count(*) FROM strategy_signal WHERE owner_scope='GUEST'"),
    }
    return counts


def preview_guest_data(db_path: Path, person_id: str) -> dict[str, Any]:
    """预览：有多少游客数据待导入、这个账号是否已经导入过。"""
    conn = _connect(db_path)
    try:
        counts = _guest_counts(conn)
        record = _adoption_record(conn, person_id) if person_id else None
        return {
            **counts,
            "total": sum(counts.values()),
            "already_adopted": bool(record),
            "adopted_at": record["adopted_at"] if record else None,
        }
    finally:
        conn.close()


def _copy_strategies(conn: sqlite3.Connection, person_id: str) -> tuple[dict[str, str], int]:
    rows = conn.execute("SELECT * FROM strategy WHERE owner_scope='GUEST'").fetchall()
    mapping: dict[str, str] = {}
    for row in rows:
        new_id = str(uuid.uuid4())
        mapping[row["id"]] = new_id
        conn.execute(
            "INSERT INTO strategy (id, name, description, code, params_json, status, version,"
            " explanation, tags_json, source, created_at, updated_at, owner_scope, owner_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'PERSON', ?)",
            (new_id, row["name"], row["description"], row["code"], row["params_json"],
             row["status"], row["version"], row["explanation"], row["tags_json"],
             row["source"], row["created_at"], row["updated_at"], person_id),
        )
    return mapping, len(rows)


def _copy_strategy_children(conn: sqlite3.Connection, mapping: dict[str, str]) -> dict[str, int]:
    versions = 0
    backtests = 0
    for old_id, new_id in mapping.items():
        for row in conn.execute(
            "SELECT version, code, params_json, created_at FROM strategy_version"
            " WHERE strategy_id = ?", (old_id,)
        ).fetchall():
            conn.execute(
                "INSERT OR IGNORE INTO strategy_version (strategy_id, version, code, params_json, created_at)"
                " VALUES (?,?,?,?,?)",
                (new_id, row["version"], row["code"], row["params_json"], row["created_at"]),
            )
            versions += 1
        for row in conn.execute(
            "SELECT * FROM strategy_backtest WHERE strategy_id = ? AND owner_scope='GUEST'",
            (old_id,),
        ).fetchall():
            conn.execute(
                "INSERT INTO strategy_backtest (id, strategy_id, market, code, count, result_json,"
                " created_at, owner_scope) VALUES (?,?,?,?,?,?,?, 'PERSON')",
                (str(uuid.uuid4()), new_id, row["market"], row["code"], row["count"],
                 row["result_json"], row["created_at"]),
            )
            backtests += 1
    return {"versions": versions, "backtests": backtests}


def _copy_memories(conn: sqlite3.Connection) -> int:
    rows = conn.execute("SELECT * FROM memory WHERE owner_scope='GUEST'").fetchall()
    for row in rows:
        conn.execute(
            "INSERT INTO memory (id, category, key, value, source, source_type, created_at,"
            " updated_at, expired, owner_scope) VALUES (?,?,?,?,?,?,?,?,?, 'PERSON')",
            (str(uuid.uuid4()), row["category"], row["key"], row["value"], row["source"],
             row["source_type"], row["created_at"], row["updated_at"], row["expired"]),
        )
    return len(rows)


def _copy_advices(conn: sqlite3.Connection) -> tuple[dict[str, str], int]:
    rows = conn.execute("SELECT * FROM advice WHERE owner_scope='GUEST'").fetchall()
    mapping: dict[str, str] = {}
    for row in rows:
        new_id = str(uuid.uuid4())
        mapping[row["id"]] = new_id
        # order_client_id 指向外部委托，复制过来会撞号：副本一律置空，由用户重新下单
        conn.execute(
            "INSERT INTO advice (id, created_at, trade_date, symbol, market, side, qty,"
            " price_ref, stop_loss, position_pct, thesis, confidence, evidence_json, status,"
            " decided_at, reject_reason, order_client_id, source, owner_scope)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, NULL, ?, 'PERSON')",
            (new_id, row["created_at"], row["trade_date"], row["symbol"], row["market"],
             row["side"], row["qty"], row["price_ref"], row["stop_loss"], row["position_pct"],
             row["thesis"], row["confidence"], row["evidence_json"], row["status"],
             row["decided_at"], row["reject_reason"], row["source"]),
        )
    return mapping, len(rows)


def _copy_outcomes(conn: sqlite3.Connection, advice_map: dict[str, str]) -> int:
    n = 0
    for old_id, new_id in advice_map.items():
        row = conn.execute(
            "SELECT settle_date, horizon_days, price_at_settle, pnl_pct, hit_stop, outcome"
            " FROM advice_outcome WHERE advice_id = ?", (old_id,)
        ).fetchone()
        if not row:
            continue
        conn.execute(
            "INSERT OR IGNORE INTO advice_outcome (advice_id, settle_date, horizon_days,"
            " price_at_settle, pnl_pct, hit_stop, outcome) VALUES (?,?,?,?,?,?,?)",
            (new_id, row["settle_date"], row["horizon_days"], row["price_at_settle"],
             row["pnl_pct"], row["hit_stop"], row["outcome"]),
        )
        n += 1
    return n


def _copy_signals(conn: sqlite3.Connection, strategy_map: dict[str, str],
                  advice_map: dict[str, str]) -> int:
    rows = conn.execute("SELECT * FROM strategy_signal WHERE owner_scope='GUEST'").fetchall()
    for row in rows:
        conn.execute(
            "INSERT INTO strategy_signal (id, strategy_id, advice_id, symbol, market, side, qty,"
            " price_ref, stop_loss, reason, conflict_status, conflict_with, is_paper, created_at,"
            " owner_scope) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'PERSON')",
            (str(uuid.uuid4()), strategy_map.get(row["strategy_id"], row["strategy_id"]),
             advice_map.get(row["advice_id"] or "", row["advice_id"]), row["symbol"],
             row["market"], row["side"], row["qty"], row["price_ref"], row["stop_loss"],
             row["reason"], row["conflict_status"], row["conflict_with"], row["is_paper"],
             row["created_at"]),
        )
    return len(rows)


def adopt_guest_data(db_path: Path, person_id: str, *, confirm: bool) -> dict[str, Any]:
    """把游客数据复制进 PERSON 空间。``confirm`` 必须为 True（不自动导入）。"""
    if not person_id:
        raise AdoptError("缺少登录身份（person_id），不能导入")
    if not confirm:
        raise AdoptError("导入游客数据需要显式确认（confirm=true）")

    conn = _connect(db_path)
    try:
        record = _adoption_record(conn, person_id)
        if record:
            return {
                "ok": True,
                "already_adopted": True,
                "adopted_at": record["adopted_at"],
                "copied": record["detail"],
            }

        counts = _guest_counts(conn)
        if sum(counts.values()) == 0:
            conn.execute(
                "INSERT OR REPLACE INTO guest_adoption (person_id, adopted_at, detail_json)"
                " VALUES (?,?,?)", (person_id, _now(), json.dumps({**counts, "skipped": True}))
            )
            conn.commit()
            return {"ok": True, "already_adopted": False, "copied": counts, "empty": True}

        strategy_map, strategies = _copy_strategies(conn, person_id)
        children = _copy_strategy_children(conn, strategy_map)
        memories = _copy_memories(conn)
        advice_map, advices = _copy_advices(conn)
        outcomes = _copy_outcomes(conn, advice_map)
        signals = _copy_signals(conn, strategy_map, advice_map)

        copied = {
            "strategies": strategies,
            "versions": children["versions"],
            "backtests": children["backtests"],
            "memories": memories,
            "advices": advices,
            "outcomes": outcomes,
            "signals": signals,
        }
        adopted_at = _now()
        conn.execute(
            "INSERT INTO guest_adoption (person_id, adopted_at, detail_json) VALUES (?,?,?)",
            (person_id, adopted_at, json.dumps(copied)),
        )
        conn.commit()
        return {"ok": True, "already_adopted": False, "adopted_at": adopted_at, "copied": copied}
    finally:
        conn.close()
