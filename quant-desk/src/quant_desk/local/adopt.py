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

import contextlib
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
    """预览：有多少游客数据待导入、这个账号是否已经导入过、会与现有数据重复多少。

    P6：预览必须给"冲突提示"——复制一律新建 id，不会撞主键，但同名策略和同日同股
    的建议会在界面上出现两份。用户要在点确认之前看到这个数，而不是导入后才发现。
    """
    conn = _connect(db_path)
    try:
        counts = _guest_counts(conn)
        record = _adoption_record(conn, person_id) if person_id else None
        dup_strategies = _count(conn, """
            SELECT count(*) FROM strategy g
            WHERE g.owner_scope='GUEST' AND EXISTS (
                SELECT 1 FROM strategy p
                WHERE p.owner_scope='PERSON' AND p.name = g.name)
        """)
        dup_advices = _count(conn, """
            SELECT count(*) FROM advice g
            WHERE g.owner_scope='GUEST' AND EXISTS (
                SELECT 1 FROM advice p
                WHERE p.owner_scope='PERSON' AND p.trade_date = g.trade_date
                  AND p.symbol = g.symbol AND p.side = g.side)
        """)
        warnings: list[str] = []
        if dup_strategies:
            warnings.append(f"{dup_strategies} 条策略与个人空间同名：导入后会各存一份")
        if dup_advices:
            warnings.append(f"{dup_advices} 条建议与个人空间同日同股同向重复：导入后会各存一份")
        return {
            **counts,
            "total": sum(counts.values()),
            "already_adopted": bool(record),
            "adopted_at": record["adopted_at"] if record else None,
            "conflicts": {"strategies": dup_strategies, "advices": dup_advices},
            "warnings": warnings,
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


def _copy_memories(conn: sqlite3.Connection) -> tuple[int, int]:
    """复制游客记忆；**个人空间里已有同一条就不再复制**，返回 (新增, 跳过)。

    ``memory`` 表没有 owner_id，PERSON 空间是全局一份，而 GUEST 行按口径必须保留
    （退出登录后数据还在）。两边叠加的直接后果是界面按 ``all_owners=true`` 取数时
    同一条记忆出现两行（2026-11-28 深度测试实测 4 条实为 2 条），删一行刷新又出来。
    这里按「分类 + 键 + 值 + 来源 + 创建/更新时间 + 过期位」判重，不重复追加；
    第二个账号再导入同一批游客记忆时也不会凭空多一份。
    """
    rows = conn.execute("SELECT * FROM memory WHERE owner_scope='GUEST'").fetchall()
    copied = 0
    skipped = 0
    for row in rows:
        exists = conn.execute(
            "SELECT 1 FROM memory WHERE owner_scope='PERSON' AND category = ? AND key = ?"
            " AND value = ? AND IFNULL(source,'') = IFNULL(?, '')"
            " AND IFNULL(source_type,'') = IFNULL(?, '')"
            " AND created_at = ? AND updated_at = ? AND IFNULL(expired,0) = IFNULL(?, 0)"
            " LIMIT 1",
            (row["category"], row["key"], row["value"], row["source"], row["source_type"],
             row["created_at"], row["updated_at"], row["expired"]),
        ).fetchone()
        if exists:
            skipped += 1
            continue
        conn.execute(
            "INSERT INTO memory (id, category, key, value, source, source_type, created_at,"
            " updated_at, expired, owner_scope) VALUES (?,?,?,?,?,?,?,?,?, 'PERSON')",
            (str(uuid.uuid4()), row["category"], row["key"], row["value"], row["source"],
             row["source_type"], row["created_at"], row["updated_at"], row["expired"]),
        )
        copied += 1
    return copied, skipped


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
    """把游客数据复制进 PERSON 空间。``confirm`` 必须为 True（不自动导入）。

    P6 口径：
    - **单事务**：任何一张表复制失败整体回滚，不留下"导了一半"的半个账号；
    - **幂等**：同一 person 只成功一次（``guest_adoption`` 是凭据，不是计数器）；
    - **审计**：成功写 ``adopt``，失败写 ``adopt_failed``（失败也要留痕，便于排查）；
    - **不出机**：只动本机 sqlite 里的归属字段，不发任何云端请求。
    """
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

        conn.execute("BEGIN")
        strategy_map, strategies = _copy_strategies(conn, person_id)
        children = _copy_strategy_children(conn, strategy_map)
        memories, memories_skipped = _copy_memories(conn)
        advice_map, advices = _copy_advices(conn)
        outcomes = _copy_outcomes(conn, advice_map)
        signals = _copy_signals(conn, strategy_map, advice_map)

        copied = {
            "strategies": strategies,
            "versions": children["versions"],
            "backtests": children["backtests"],
            "memories": memories,
            "memories_skipped": memories_skipped,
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
    except Exception as exc:
        # 复制中途失败：整体回滚，绝不留下"导了一半"的个人空间
        with contextlib.suppress(sqlite3.Error):
            conn.rollback()
        _safe_audit(db_path, f"PERSON:{person_id}", "adopt_failed",
                    f"{type(exc).__name__}: {str(exc)[:120]}")
        raise
    finally:
        conn.close()

    _safe_audit(db_path, f"PERSON:{person_id}", "adopt",
                ",".join(f"{k}={v}" for k, v in copied.items()))
    return {"ok": True, "already_adopted": False, "adopted_at": adopted_at, "copied": copied}


def _safe_audit(db_path: Path, actor: str, action: str, target: str) -> None:
    """审计写失败不影响导入结果（它只是留痕，不是业务事务的一部分）。"""
    try:
        from .guest_profile import audit as write_audit

        write_audit(db_path, actor, action, target)
    except Exception:   # noqa: BLE001
        pass
