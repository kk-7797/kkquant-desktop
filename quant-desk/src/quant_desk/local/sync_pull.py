"""云端增量拉取的本机应用层（P4 / F05 F07）。

方向是固定的：**前端拿云端 `GET /quant/sync/changes` 的结果，再交给本机应用**。
本机引擎不主动出网、也不允许云端回连 127.0.0.1（C-01/C-02），所以"拉"这个动作
发生在桌面端，而"落到本机库"发生在这里。

三条不变式（与 6.2.6 / 6.2.7 对齐，写进代码）：
1. **拉取不改本机执行态**：应用只写"同步元数据"（``sync_state`` 的 server_seq /
   cloud 快照 / tombstone）与 ``sync_conflict``，绝不覆盖业务行。建议、策略的
   执行态本机权威（C-04），云端更高的 rev 不等于可以改本机。
2. **整批成功才推进游标**：任一页应用失败保持原 ``last_seq``；重放必须幂等，
   靠 ``sync_state.server_seq`` 去重（同 seq 再来一次只记 skipped）。
3. **冲突不自动合并**：本地有未上云的改动、或云端 rev 落后于本地 rev 时，
   记一条 ``sync_conflict``（带双方快照），等用户裁决。

删除（``op=delete``）在 ``sync_state.deleted_at`` 留 tombstone：不物理删业务行，
但后续同 rowId 的 upsert 不会让它"复活"（除非用户显式裁决）。
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "STREAMS", "SYNC_RESOLUTIONS", "add_conflict", "apply_changes", "cursor_of",
    "list_conflicts", "resolve_conflict", "count_conflicts", "synced_rev_of",
]

# 6.2.6.4：stream ∈ advice / alert / strategy / account
STREAMS = ("advice", "alert", "strategy", "account")

# 6.2.7.4：裁决动作允许集合
SYNC_RESOLUTIONS = ("keep_local", "use_cloud", "save_as_copy")

# 交易/建议类：不提供"使用云端"——把执行态改回未执行是不可接受的（6.2.7.3）
_NO_USE_CLOUD_STREAM = {"advice"}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _hash(payload: Any) -> str:
    import hashlib

    text = payload if isinstance(payload, str) else json.dumps(
        payload or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cursor_of(db_path: Path, stream: str, *, owner_scope: str,
              owner_id: str) -> int:
    """读本流游标。没有记录按 0 起步（等价"从头拉一次"）。"""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT last_seq FROM sync_cursor WHERE stream=? AND owner_scope=? AND owner_id=?",
            (stream, owner_scope, owner_id)).fetchone()
        return int(row["last_seq"]) if row else 0
    finally:
        conn.close()


def _table_of(stream: str) -> str:
    """stream 与业务表同名（advice/alert/strategy/account 一一对应）。"""
    return stream


def apply_changes(db_path: Path, *, stream: str, items: Iterable[dict[str, Any]],
                  next_seq: int, owner_scope: str, owner_id: str) -> dict[str, Any]:
    """应用一页云端变更，返回 applied / skipped / conflicts 与推进后的游标。

    调用方（桌面端）在一批的所有页都应用成功后才认为拉取完成；这里每调用一次
    就把 ``next_seq`` 落库——因为"一页成功"本身就是稳定点（6.2.6.3）。
    应用过程整体在一个事务里：中途异常全部回滚，游标不动。
    """
    if stream not in STREAMS:
        raise ValueError(f"未知 stream：{stream}")
    table = _table_of(stream)
    now = _now()
    rows = sorted(list(items), key=lambda it: (0 if str(it.get("op")) == "delete" else 1,
                                               int(it.get("serverSeq") or 0)))
    applied = skipped = conflicts = 0

    conn = _connect(db_path)
    try:
        conn.execute("BEGIN")
        for it in rows:
            row_id = str(it.get("rowId") or "").strip()
            if not row_id:
                skipped += 1
                continue
            seq = int(it.get("serverSeq") or 0)
            cloud_rev = int(it.get("rev") or 0)
            op = "delete" if str(it.get("op") or "").lower() == "delete" else "upsert"
            cloud_payload = it.get("payload") if isinstance(it.get("payload"), dict) else {}
            cloud_hash = _hash(cloud_payload)

            state = conn.execute(
                "SELECT * FROM sync_state WHERE table_name=? AND row_id=?"
                " AND owner_scope=? AND owner_id=?",
                (table, row_id, owner_scope, owner_id)).fetchone()
            if state is not None and int(state["server_seq"] or 0) >= seq and seq > 0:
                # 同 seq 重放：幂等命中，不重复记冲突
                skipped += 1
                continue
            if state is not None and state["deleted_at"] and op == "upsert":
                # tombstone 优先：云端已删的行不能被后续（更早序号的）upsert 复活
                skipped += 1
                continue

            local_payload, local_rev, local_dirty = _local_view(
                conn, table, row_id, owner_scope, owner_id)
            conflict_kind = _conflict_kind(
                op=op, cloud_rev=cloud_rev, local_rev=local_rev,
                cloud_hash=cloud_hash, local_hash=_hash(local_payload),
                local_exists=local_payload is not None, local_dirty=local_dirty)

            if conflict_kind:
                _record_conflict(conn, table=table, row_id=row_id, kind=conflict_kind,
                                 owner_scope=owner_scope, owner_id=owner_id,
                                 local_rev=local_rev, cloud_rev=cloud_rev,
                                 local_hash=_hash(local_payload),
                                 cloud_hash=cloud_hash,
                                 local_payload=local_payload, cloud_payload=cloud_payload)
                conflicts += 1
                continue

            # 只写同步元数据：业务行由本机权威，拉取不覆盖（C-04）
            conn.execute(
                """
                INSERT INTO sync_state
                    (table_name, row_id, owner_scope, owner_id, local_rev, synced_rev,
                     payload_hash, server_seq, last_pulled_at, deleted_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(table_name, row_id, owner_scope, owner_id) DO UPDATE SET
                    synced_rev = excluded.synced_rev,
                    payload_hash = excluded.payload_hash,
                    server_seq = excluded.server_seq,
                    last_pulled_at = excluded.last_pulled_at,
                    deleted_at = excluded.deleted_at
                """,
                (table, row_id, owner_scope, owner_id, local_rev, cloud_rev,
                 cloud_hash, seq, now, now if op == "delete" else None),
            )
            applied += 1

        conn.execute(
            """
            INSERT INTO sync_cursor (stream, owner_scope, owner_id, last_seq, updated_at)
            VALUES (?,?,?,?,?)
            ON CONFLICT(stream, owner_scope, owner_id) DO UPDATE SET
                last_seq = MAX(sync_cursor.last_seq, excluded.last_seq),
                updated_at = excluded.updated_at
            """,
            (stream, owner_scope, owner_id, int(next_seq), now),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {"applied": applied, "skipped": skipped, "conflicts": conflicts,
            "cursor": int(next_seq)}


def _local_view(conn: sqlite3.Connection, table: str, row_id: str,
                owner_scope: str, owner_id: str) -> tuple[dict | None, int, bool]:
    """取本机该行的可见快照、修订号，以及"是否有未上云的改动"。"""
    if table not in ("advice", "strategy", "alert", "account"):
        return None, 0, False
    try:
        row = conn.execute("SELECT * FROM " + table + " WHERE id=?",
                           (row_id,)).fetchone()
    except sqlite3.OperationalError:
        return None, 0, False       # 本机没有这张表（如 account）
    if row is None:
        return None, 0, False
    data = dict(row)
    # 本机未上云的改动：outbox 里还有该行的未同步事件
    pending = conn.execute(
        "SELECT 1 FROM sync_outbox WHERE table_name=? AND row_id=? AND synced_at IS NULL"
        " LIMIT 1", (table, row_id)).fetchone()
    local_rev = int(data.get("rev") or 0) if table == "strategy" else 0
    state = conn.execute(
        "SELECT local_rev FROM sync_state WHERE table_name=? AND row_id=?"
        " AND owner_scope=? AND owner_id=?",
        (table, row_id, owner_scope, owner_id)).fetchone()
    if state is not None:
        local_rev = max(local_rev, int(state["local_rev"] or 0))
    return data, local_rev, pending is not None


def _conflict_kind(*, op: str, cloud_rev: int, local_rev: int, cloud_hash: str,
                   local_hash: str, local_exists: bool, local_dirty: bool) -> str | None:
    """三类冲突（6.2.7.3）：delete / version / content；否则 None 表示可安全登记。"""
    if op == "delete":
        # 本机有未上云的改动却被云端删了：删除冲突，必须人工裁决
        return "delete" if local_dirty else None
    if not local_exists:
        return None                      # 本机没有这行：纯投影，直接登记
    if cloud_rev < local_rev:
        return "version"                 # 云端落后于本机（本机权威）
    if local_dirty and cloud_hash != local_hash:
        return "content"                 # 两端都改过同一行
    return None


def _record_conflict(conn: sqlite3.Connection, *, table: str, row_id: str, kind: str,
                     owner_scope: str, owner_id: str, local_rev: int, cloud_rev: int,
                     local_hash: str, cloud_hash: str,
                     local_payload: dict | None, cloud_payload: dict) -> str:
    # 同一行同一类冲突不重复刷：未解决的同(表,行,kind)记录复用，避免每轮拉取都新增
    dup = conn.execute(
        "SELECT id FROM sync_conflict WHERE table_name=? AND row_id=? AND kind=?"
        " AND owner_scope=? AND owner_id=? AND resolved_at IS NULL LIMIT 1",
        (table, row_id, kind, owner_scope, owner_id)).fetchone()
    if dup is not None:
        conn.execute(
            "UPDATE sync_conflict SET local_rev=?, cloud_rev=?, local_hash=?, cloud_hash=?,"
            " local_payload=?, cloud_payload=? WHERE id=?",
            (local_rev, cloud_rev, local_hash, cloud_hash,
             json.dumps(local_payload, ensure_ascii=False) if local_payload else None,
             json.dumps(cloud_payload, ensure_ascii=False), dup["id"]),
        )
        return str(dup["id"])
    cid = f"cf-{uuid.uuid4().hex[:12]}"
    conn.execute(
        "INSERT INTO sync_conflict (id, table_name, row_id, owner_scope, owner_id, kind,"
        " local_rev, cloud_rev, local_hash, cloud_hash, local_payload, cloud_payload,"
        " created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (cid, table, row_id, owner_scope, owner_id, kind, local_rev, cloud_rev,
         local_hash, cloud_hash,
         json.dumps(local_payload, ensure_ascii=False) if local_payload else None,
         json.dumps(cloud_payload, ensure_ascii=False), _now()),
    )
    return cid


def synced_rev_of(db_path: Path, table: str, row_id: str, owner_scope: str,
                  owner_id: str) -> int:
    """该行已同步到云端的修订号（P5 判断"云端副本是否已被推高"用）。"""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT synced_rev FROM sync_state WHERE table_name=? AND row_id=?"
            " AND owner_scope=? AND owner_id=?",
            (table, row_id, owner_scope, owner_id)).fetchone()
        return int(row["synced_rev"] or 0) if row else 0
    finally:
        conn.close()


def add_conflict(db_path: Path, *, table: str, row_id: str, kind: str,
                 owner_scope: str, owner_id: str, local_rev: int = 0,
                 cloud_rev: int = 0, local_payload: dict | None = None,
                 cloud_payload: dict | None = None) -> str:
    """外部路径（如策略转存）发现冲突时登记一条，共用同一套去重与快照口径。"""
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN")
        cid = _record_conflict(
            conn, table=table, row_id=row_id, kind=kind, owner_scope=owner_scope,
            owner_id=owner_id, local_rev=local_rev, cloud_rev=cloud_rev,
            local_hash=_hash(local_payload or {}),
            cloud_hash=_hash(cloud_payload or {}),
            local_payload=local_payload, cloud_payload=cloud_payload)
        conn.commit()
        return cid
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def list_conflicts(db_path: Path, *, owner_scope: str, owner_id: str,
                   include_resolved: bool = False) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        sql = ("SELECT * FROM sync_conflict WHERE owner_scope=? AND owner_id=?")
        if not include_resolved:
            sql += " AND resolved_at IS NULL"
        sql += " ORDER BY created_at DESC"
        rows = conn.execute(sql, (owner_scope, owner_id)).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            for key in ("local_payload", "cloud_payload"):
                raw = item.get(key)
                try:
                    item[key] = json.loads(raw) if raw else None
                except (TypeError, ValueError):
                    item[key] = None
            out.append(item)
        return out
    finally:
        conn.close()


def count_conflicts(db_path: Path, *, owner_scope: str, owner_id: str) -> int:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM sync_conflict WHERE owner_scope=? AND owner_id=?"
            " AND resolved_at IS NULL", (owner_scope, owner_id)).fetchone()
        return int(row["n"] or 0)
    finally:
        conn.close()


def resolve_conflict(db_path: Path, conflict_id: str, resolution: str, *,
                     owner_scope: str, owner_id: str, resolved_by: str = "") -> dict[str, Any]:
    """执行裁决（6.2.7.2 步骤 4）：一次只处理一条，写 resolved_at 与动作。

    - ``keep_local``：保留本机，并把该行重新入 outbox 再推一次（否则云端永远停在旧版）；
    - ``use_cloud``：把冲突时保存的云端快照覆盖到本机业务行（建议/交易类**不允许**）；
    - ``save_as_copy``：用新 id 落一份云端快照，原行不动（当前支持 advice）。
    """
    if resolution not in SYNC_RESOLUTIONS:
        raise ValueError(f"不允许的裁决动作：{resolution}")
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN")
        cf = conn.execute(
            "SELECT * FROM sync_conflict WHERE id=? AND owner_scope=? AND owner_id=?"
            " AND resolved_at IS NULL",
            (conflict_id, owner_scope, owner_id)).fetchone()
        if cf is None:
            raise ValueError("冲突不存在或已裁决")
        table = str(cf["table_name"])
        row_id = str(cf["row_id"])
        cloud_payload: dict | None = None
        try:
            raw = cf["cloud_payload"]
            cloud_payload = json.loads(raw) if raw else None
        except (TypeError, ValueError):
            cloud_payload = None

        if resolution == "use_cloud":
            if table in _NO_USE_CLOUD_STREAM or table not in ("strategy",):
                # 6.2.7.3：建议/交易类不提供"使用云端"，避免把执行态改回未执行
                raise ValueError("该数据域不支持使用云端（本机为权威）")
            if not cloud_payload:
                raise ValueError("缺少云端快照，无法采用")
            _write_cloud_projection(conn, table, row_id, cloud_payload)
        elif resolution == "save_as_copy":
            if table != "advice" or not cloud_payload:
                raise ValueError("该数据域暂不支持另存副本")
            _save_as_copy(conn, "advice", cloud_payload, owner_scope, owner_id)

        conn.execute(
            "UPDATE sync_conflict SET resolved_at=?, resolution=?, resolved_by=?"
            " WHERE id=?", (_now(), resolution, resolved_by or "local", conflict_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    # 重新入队在事务提交之后（outbox 自己有连接，不能嵌在同一个 BEGIN 里）
    if resolution == "keep_local":
        _requeue(db_path, table, row_id, owner_scope, owner_id)
    return {"id": conflict_id, "resolution": resolution, "ok": True}


def _write_cloud_projection(conn: sqlite3.Connection, table: str, row_id: str,
                            payload: dict[str, Any]) -> None:
    """把云端快照写进本机投影表（只写已知列，不整行覆盖）。"""
    if table != "strategy":
        return
    cols = {r[1] for r in conn.execute("PRAGMA table_info(strategy)").fetchall()}
    allowed = [k for k in ("name", "status", "storage_state", "cloud_id", "rev")
               if k in cols and k in payload]
    if not allowed:
        return
    conn.execute(
        "UPDATE strategy SET " + ", ".join(f"{k}=?" for k in allowed) + " WHERE id=?",
        [*(payload[k] for k in allowed), row_id])


def _save_as_copy(conn: sqlite3.Connection, table: str, payload: dict[str, Any],
                  owner_scope: str, owner_id: str) -> str:
    new_id = f"{payload.get('id') or 'adv'}-copy-{uuid.uuid4().hex[:6]}"
    now = _now()
    conn.execute(
        "INSERT INTO advice (id, created_at, trade_date, symbol, market, side, qty,"
        " price_ref, stop_loss, position_pct, thesis, confidence, evidence_json,"
        " status, source, owner_scope, owner_id)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (new_id, now, str(payload.get("trade_date") or now[:10]),
         str(payload.get("symbol") or ""), str(payload.get("market") or "USHA"),
         str(payload.get("side") or "buy"), int(payload.get("qty") or 0),
         payload.get("price_ref"), payload.get("stop_loss"), payload.get("position_pct"),
         str(payload.get("thesis") or ""), str(payload.get("confidence") or "medium"),
         json.dumps(payload.get("evidence") or {}, ensure_ascii=False),
         str(payload.get("status") or "proposed"), "sync_copy", owner_scope, owner_id),
    )
    return new_id


def _requeue(db_path: Path, table: str, row_id: str,
             owner_scope: str, owner_id: str) -> None:
    """保留本地 = 把本机版本再推一次云端（否则云端永远停在落后于本机的版本）。"""
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM " + table + " WHERE id=?", (row_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        return
    payload = {k: v for k, v in dict(row).items() if k not in ("owner_scope", "owner_id")}
    # 走 outbox 的统一入队（同 biz_key 合并成一行，rev+1），不自己拼 SQL
    from .sync_outbox import SyncOutboxStore

    SyncOutboxStore(Path(db_path)).enqueue_change(
        table_name=table, row_id=row_id, op="upsert", payload=payload,
        owner_scope=owner_scope, owner_id=owner_id)
