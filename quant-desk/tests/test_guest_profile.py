"""游客 profile 测试：guest_id 幂等生成、last_mode 更新、审计落库。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from quant_desk.local.guest_profile import audit, ensure_guest_id, set_last_mode
from quant_desk.local.migration import run_migration


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "quant_desk.sqlite3"
    run_migration(path)
    return path


def test_ensure_guest_id_generates_once_and_is_stable(db: Path):
    first = ensure_guest_id(db)
    assert first
    second = ensure_guest_id(db)
    assert second == first

    conn = sqlite3.connect(str(db))
    row = conn.execute("SELECT guest_id, last_mode FROM local_profile").fetchone()
    conn.close()
    assert row[0] == first


def test_set_last_mode_updates_profile(db: Path):
    ensure_guest_id(db)
    set_last_mode(db, "SIGNED_IN")

    conn = sqlite3.connect(str(db))
    mode = conn.execute("SELECT last_mode FROM local_profile").fetchone()[0]
    conn.close()
    assert mode == "SIGNED_IN"


def test_audit_writes_actor_action_target(db: Path):
    audit(db, "PERSON:u-1", "login", "session-1")
    audit(db, "GUEST:abc", "view", None)

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT actor, action, target FROM local_audit ORDER BY created_at"
    ).fetchall()
    conn.close()
    assert len(rows) == 2
    assert rows[0]["actor"] == "PERSON:u-1"
    assert rows[0]["action"] == "login"
    assert rows[0]["target"] == "session-1"
    assert rows[1]["target"] is None
