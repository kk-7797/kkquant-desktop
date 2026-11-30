"""JSON 导入导出：游客态数据可导出为 JSON，登录态可导入。

冲突按 ``updated_at`` + 用户显式选择，不自动覆盖。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

EXPORT_TABLES = ["strategy", "memory", "advice", "strategy_backtest"]


def export_guest_data(db_path: Path) -> dict[str, Any]:
    """导出所有 GUEST 行为 JSON dict。"""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        result: dict[str, Any] = {
            "exported_at": datetime.now().isoformat(),
            "owner_scope": "GUEST",
            "tables": {},
        }
        for table in EXPORT_TABLES:
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE owner_scope = 'GUEST'"
            ).fetchall()
            result["tables"][table] = [dict(r) for r in rows]
        return result
    finally:
        conn.close()


def import_to_person(
    db_path: Path,
    data: dict[str, Any],
    person_id: str,
    on_conflict: str = "skip",
) -> dict[str, int]:
    """将导出的 JSON 数据导入为 PERSON 行。

    ``on_conflict``: ``"skip"`` 跳过冲突 | ``"overwrite"`` 按 updated_at 覆盖。
    返回各表导入计数。
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    counts: dict[str, int] = {}
    try:
        for table in EXPORT_TABLES:
            rows = data.get("tables", {}).get(table, [])
            imported = 0
            for row in rows:
                existing = conn.execute(
                    f"SELECT id, updated_at FROM {table} "
                    f"WHERE id = ? AND owner_scope = 'PERSON' AND owner_id = ?",
                    (row["id"], person_id),
                ).fetchone()
                if existing:
                    if on_conflict == "overwrite":
                        existing_updated = (
                            existing["updated_at"] if "updated_at" in existing.keys() else ""
                        )
                        new_updated = row.get("updated_at", "")
                        if new_updated > existing_updated:
                            _update_row(conn, table, row, person_id)
                            imported += 1
                    continue
                _insert_row(conn, table, row, person_id)
                imported += 1
            counts[table] = imported
        conn.commit()
        return counts
    finally:
        conn.close()


def _insert_row(
    conn: sqlite3.Connection,
    table: str,
    row: dict[str, Any],
    person_id: str,
) -> None:
    # 归属列由导入流程统一改写为 PERSON，不能沿用导出快照里的 GUEST 值，
    # 否则列重复时 SQLite 取左侧快照值，个人空间归属丢失。
    owner_cols = {"owner_scope", "owner_id"}
    cols = [c for c in row if c not in owner_cols]
    placeholders = ", ".join(["?"] * (len(cols) + 2))
    col_list = ", ".join(cols + ["owner_scope", "owner_id"])
    values = [row[c] for c in cols] + ["PERSON", person_id]
    conn.execute(
        f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})",
        values,
    )


def _update_row(
    conn: sqlite3.Connection,
    table: str,
    row: dict[str, Any],
    person_id: str,
) -> None:
    owner_cols = {"id", "owner_scope", "owner_id"}
    cols = [c for c in row if c not in owner_cols]
    set_clause = ", ".join(f"{c} = ?" for c in cols)
    values = [row[c] for c in cols] + [row["id"], person_id]
    conn.execute(
        f"UPDATE {table} SET {set_clause} "
        f"WHERE id = ? AND owner_scope = 'PERSON' AND owner_id = ?",
        values,
    )
