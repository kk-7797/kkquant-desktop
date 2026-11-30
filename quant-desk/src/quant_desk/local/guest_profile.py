"""游客 profile 管理：生成 guest_id、记录 last_mode、审计日志。"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path


def ensure_guest_id(db_path: Path) -> str:
    """确保 local_profile 有一个 guest_id；不存在则生成。"""
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT guest_id FROM local_profile LIMIT 1"
        ).fetchone()
        if row:
            return row[0]
        guest_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO local_profile (guest_id, schema_version, created_at, last_mode) "
            "VALUES (?, 1, ?, 'GUEST')",
            (guest_id, datetime.now().isoformat()),
        )
        conn.commit()
        return guest_id
    finally:
        conn.close()


def set_last_mode(db_path: Path, mode: str) -> None:
    """更新 local_profile.last_mode（GUEST / SIGNED_IN）。"""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "UPDATE local_profile SET last_mode = ?", (mode,)
        )
        conn.commit()
    finally:
        conn.close()


def audit(db_path: Path, actor: str, action: str, target: str | None = None) -> None:
    """写一条 local_audit 记录。actor 格式：``GUEST:<guest_id>`` 或 ``PERSON:<person_id>``。"""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "INSERT INTO local_audit (id, actor, action, target, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), actor, action, target, datetime.now().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()
