"""一键清空本机全部业务数据：整库表清空 + 业务 JSON / 备份删除。

高危不可逆入口，断言两件事：
  - 库内业务表被清空、非白名单文件与子目录保留；
  - ``/api/local/ops/purge-all`` 端点可达并返回重启标识。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.local import ops
from quant_desk.local.migration import run_migration
from quant_desk.local.sync_outbox import SyncOutboxStore


@pytest.fixture()
def client(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    app = create_app()
    app.state.settings = SimpleNamespace(data_dir=tmp_path)
    return TestClient(app), db


def _seed_outbox(db: Path) -> None:
    store = SyncOutboxStore(db)
    store.enqueue(
        client_order_id="gl-1",
        payload={"symbol": "600000", "side": "buy", "qty": 100},
        channel="fqgate", owner_scope="PERSON", owner_id="u1",
    )


def test_purge_all_clears_tables_and_whitelisted_files(tmp_path: Path) -> None:
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    _seed_outbox(db)

    # 业务态 JSON / 备份（应被删）
    (tmp_path / "accounts.json").write_text("{}", encoding="utf-8")
    (tmp_path / "paper_account.json").write_text("{}", encoding="utf-8")
    (tmp_path / "paper_account_person-u1.json").write_text("{}", encoding="utf-8")
    (tmp_path / "monitor_rules.json").write_text("[]", encoding="utf-8")
    (tmp_path / "quant_desk.sqlite3.v14.bak").write_text("old", encoding="utf-8")
    # 非白名单文件（应保留）
    (tmp_path / "custom.json").write_text("keep", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("keep", encoding="utf-8")

    result = ops.purge_all_local_data(tmp_path)

    # 库表已空
    conn = sqlite3.connect(str(db))
    try:
        outbox = conn.execute("SELECT COUNT(*) FROM sync_outbox").fetchone()[0]
    finally:
        conn.close()
    assert outbox == 0

    # 白名单业务文件与备份删除，非白名单保留
    assert not (tmp_path / "accounts.json").exists()
    assert not (tmp_path / "paper_account.json").exists()
    assert not (tmp_path / "paper_account_person-u1.json").exists()
    assert not (tmp_path / "monitor_rules.json").exists()
    assert not (tmp_path / "quant_desk.sqlite3.v14.bak").exists()
    assert (tmp_path / "custom.json").exists()
    assert (tmp_path / "notes.txt").exists()

    assert result["restartRequired"] is True
    assert "paper_account.json" in result["deletedFiles"]
    assert result["tables"], "应返回各表删除计数"


def test_purge_all_endpoint_returns_restart_flag(client) -> None:
    tc, db = client
    _seed_outbox(db)

    resp = tc.post("/api/local/ops/purge-all")

    assert resp.status_code == 200
    body = resp.json()
    assert body["restartRequired"] is True
    assert isinstance(body["deletedFiles"], list)
    assert isinstance(body["tables"], dict)
