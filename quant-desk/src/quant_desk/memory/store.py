"""记忆存储层（sqlite3，复用 quant_desk.sqlite3）。"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Memory, MemoryCreate, MemoryUpdate

__all__ = ["MemoryStore"]


_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory (
    id          TEXT PRIMARY KEY,
    category    TEXT NOT NULL,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    source      TEXT NOT NULL,
    source_type TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    expired     INTEGER NOT NULL DEFAULT 0,
    owner_scope TEXT NOT NULL DEFAULT 'GUEST'
);

CREATE INDEX IF NOT EXISTS idx_memory_category ON memory(category, expired);
CREATE INDEX IF NOT EXISTS idx_memory_key ON memory(key);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class MemoryStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def create(self, req: MemoryCreate, *,
               owner_scope: str = "GUEST") -> Memory:
        mid = f"mem-{uuid.uuid4().hex[:12]}"
        now = _now()
        self._conn.execute(
            "INSERT INTO memory (id, category, key, value, source, source_type, "
            "created_at, updated_at, expired, owner_scope) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (mid, req.category, req.key, req.value, req.source,
             req.source_type, now, now, 0, owner_scope))
        self._conn.commit()
        return self.get(mid)  # type: ignore[return-value]

    def get(self, memory_id: str) -> Memory | None:
        row = self._conn.execute(
            "SELECT * FROM memory WHERE id=?", (memory_id,)).fetchone()
        return _row_to_memory(row) if row else None

    def list(self, *, category: str | None = None,
             include_expired: bool = False,
             owner_scope: str | None = None) -> list[Memory]:
        sql = "SELECT * FROM memory WHERE 1=1"
        params: list[Any] = []
        if category:
            sql += " AND category=?"
            params.append(category)
        if not include_expired:
            sql += " AND expired=0"
        if owner_scope:
            sql += " AND owner_scope=?"
            params.append(owner_scope)
        rows = self._conn.execute(sql + " ORDER BY updated_at DESC", params).fetchall()
        return [_row_to_memory(r) for r in rows]

    def update(self, memory_id: str, req: MemoryUpdate,
               owner_scope: str | None = None) -> bool:
        fields: list[str] = []
        params: list[Any] = []
        if req.value is not None:
            fields.append("value=?")
            params.append(req.value)
        if req.expired is not None:
            fields.append("expired=?")
            params.append(int(req.expired))
        if not fields:
            return False
        fields.append("updated_at=?")
        params.append(_now())
        params.append(memory_id)
        sql = f"UPDATE memory SET {', '.join(fields)} WHERE id=?"
        if owner_scope:
            sql += " AND owner_scope=?"
            params.append(owner_scope)
        cur = self._conn.execute(sql, params)
        self._conn.commit()
        return cur.rowcount > 0

    def delete(self, memory_id: str,
               owner_scope: str | None = None) -> bool:
        """删除记忆。incident 类不可删除（事故教训永久留痕）。"""
        sql = "SELECT category FROM memory WHERE id=?"
        params: list[Any] = [memory_id]
        if owner_scope:
            sql += " AND owner_scope=?"
            params.append(owner_scope)
        row = self._conn.execute(sql, params).fetchone()
        if row is None:
            return False
        if row["category"] == "incident":
            raise ValueError("incident 类记忆不可删除（事故教训永久留痕）")
        del_sql = "DELETE FROM memory WHERE id=?"
        del_params: list[Any] = [memory_id]
        if owner_scope:
            del_sql += " AND owner_scope=?"
            del_params.append(owner_scope)
        cur = self._conn.execute(del_sql, del_params)
        self._conn.commit()
        return cur.rowcount > 0


def _row_to_memory(row: sqlite3.Row) -> Memory:
    return Memory(
        id=row["id"], category=row["category"], key=row["key"],
        value=row["value"], source=row["source"],
        source_type=row["source_type"], created_at=row["created_at"],
        updated_at=row["updated_at"], expired=bool(row["expired"]))
