"""F09 设置同步的本机侧契约（AC-14 单机零请求 / AC-15 密钥类键 422）。

边界：设置权威在云端，本机只做兜底缓存（``local_profile.settings_json``）。
这里锁的是本机这份实现的行为，不替代服务端校验——服务端仍须对同一批键回 422，
否则 AC-15 只是"客户端自觉"。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.local.migration import run_migration
from quant_desk.local.settings_store import (
    SettingsValidationError,
    default_settings,
    read_cache,
    save_from_cloud,
    save_local,
    validate_settings,
    whitelist_keys,
)

_OWNER = {"X-Owner-Scope": "ACCOUNT", "X-Owner-Id": "u1"}
_OTHER = {"X-Owner-Scope": "ACCOUNT", "X-Owner-Id": "u2"}
_STANDALONE = {"X-Owner-Scope": "STANDALONE", "X-Owner-Id": ""}


@pytest.fixture()
def client(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    app = create_app()
    app.state.settings = SimpleNamespace(data_dir=tmp_path)
    return TestClient(app), db


def test_v14_adds_settings_columns(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    version = run_migration(db)
    assert version == 17
    cols = {row[1] for row in sqlite3.connect(str(db)).execute(
        "PRAGMA table_info(local_profile)")}
    assert {"settings_json", "settings_updated_at", "settings_synced_at",
            "settings_dirty", "settings_owner"} <= cols


def test_whitelist_exposes_keys_but_not_secrets():
    keys = whitelist_keys()
    assert "ui.mode" in keys and "quant.trading_mode" in keys
    assert "ui.table.*" in keys
    assert all("token" not in k and "key" not in k.replace("ui.table.*", "") for k in keys)


def test_validate_rejects_unknown_and_secret():
    with pytest.raises(SettingsValidationError) as exc:
        validate_settings({"market.broker.password": "x", "ui.mode": "PRO", "foo.bar": "1"})
    err = exc.value
    assert "market.broker.password" in err.secret
    assert "foo.bar" in err.unknown
    assert "ui.mode" not in err.rejected_keys


def test_validate_normalizes_bools_and_ranges():
    out = validate_settings({"notify.advice": True, "sync.auto": "off",
                             "sync.interval": 600, "ui.table.width": "320"})
    assert out == {"notify.advice": "1", "sync.auto": "0",
                   "sync.interval": "600", "ui.table.width": "320"}
    with pytest.raises(SettingsValidationError) as exc:
        validate_settings({"sync.interval": 5})
    assert exc.value.invalid and exc.value.invalid[0]["key"] == "sync.interval"


def test_put_get_roundtrip_and_dirty(client):
    tc, _db = client
    resp = tc.put("/api/local/settings", headers=_OWNER,
                  json={"settings": {"notify.alert": "0", "ui.mode": "PRO"}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["settings"]["notify.alert"] == "0"
    assert body["settings"]["ui.mode"] == "PRO"
    assert body["dirty"] is True           # 还没云端确认
    assert body["ownerKey"] == "PERSON:u1"

    got = tc.get("/api/local/settings", headers=_OWNER).json()
    assert got["settings"]["notify.alert"] == "0"

    # 云端确认后清 dirty，值不变
    marked = tc.post("/api/local/settings/mark-synced", headers=_OWNER, json={}).json()
    assert marked["dirty"] is False
    assert marked["settings"]["ui.mode"] == "PRO"


def test_put_secret_key_is_422_and_names_the_key(client):
    tc, _db = client
    resp = tc.put("/api/local/settings", headers=_OWNER,
                  json={"settings": {"ui.mode": "PRO", "broker.apiKey": "sk-live"}})
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert detail["code"] == "SETTINGS_KEY_REJECTED"
    assert "broker.apiKey" in detail["secretKeys"]

    # 整个请求被拒：合法的同批键也不能落盘（避免"部分写入"造成界面与云端不一致）
    got = tc.get("/api/local/settings", headers=_OWNER).json()
    assert got["settings"]["ui.mode"] == "STANDARD"
    assert got["dirty"] is False


def test_from_cloud_overrides_and_clears_dirty(client):
    tc, _db = client
    tc.put("/api/local/settings", headers=_OWNER,
           json={"settings": {"notify.advice": "0"}})
    resp = tc.post("/api/local/settings/from-cloud", headers=_OWNER,
                   json={"settings": {"notify.advice": "1", "sync.memory": "1",
                                      "broker.apiKey": "leak"}, "syncedAt": "2026-11-25T10:00:00"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["settings"]["notify.advice"] == "1"   # 云端覆盖本机
    assert body["settings"]["sync.memory"] == "1"
    assert body["dirty"] is False
    assert body["syncedAt"] == "2026-11-25T10:00:00"
    # 云端即使带回了密钥类键，本机也不落盘、不展示
    assert "broker.apiKey" not in body["settings"]


def test_owner_change_does_not_reuse_previous_cache(client):
    tc, _db = client
    tc.put("/api/local/settings", headers=_OWNER,
           json={"settings": {"notify.advice": "0", "ui.mode": "PRO"}})
    other = tc.get("/api/local/settings", headers=_OTHER).json()
    assert other["settings"]["ui.mode"] == "STANDARD"
    assert other["settings"]["notify.advice"] == "1"
    assert other["dirty"] is False
    assert other["source"] == "owner_changed"

    # 上一个归属的值没被删掉，切回去还能读到（缓存是按归属存的）
    back = tc.get("/api/local/settings", headers=_OWNER).json()
    assert back["settings"]["ui.mode"] == "PRO"
    assert back["source"] == "cache"


def test_standalone_write_switches_cache_owner(client):
    tc, _db = client
    tc.put("/api/local/settings", headers=_OWNER, json={"settings": {"ui.mode": "PRO"}})
    tc.put("/api/local/settings", headers=_STANDALONE,
           json={"settings": {"ui.mode": "STANDARD"}})
    person = tc.get("/api/local/settings", headers=_OWNER).json()
    # 只有一行缓存（设计书落点就是 local_profile.settings_json）：单机写会顶掉账号的兜底值，
    # 账号再进来时按"归属不符"处理，等云端重新水合——不是把游客偏好套到账号上
    assert person["settings"]["ui.mode"] == "STANDARD"
    assert person["source"] == "owner_changed"
    standalone = tc.get("/api/local/settings", headers=_STANDALONE).json()
    assert standalone["settings"]["ui.mode"] == "STANDARD"


def test_reset_only_touches_whitelist(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    save_local(db, {"notify.alert": "0", "ui.mode": "PRO"}, "PERSON", "u1")
    out = read_cache(db, "PERSON", "u1")
    assert out["settings"]["notify.alert"] == "0"

    resp = save_from_cloud(db, {}, "PERSON", "u1")
    assert resp["settings"]["notify.alert"] == "1"
    assert resp["settings"]["ui.mode"] == "STANDARD"


def test_data_switches_whitelisted_and_apply_live(tmp_path: Path):
    """data.gate / data.probe.auto 进白名单；保存后当次请求就改进程配置。"""
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    app = create_app()
    settings = SimpleNamespace(data_dir=tmp_path,
                               data=SimpleNamespace(gate=False))
    app.state.settings = settings
    tc = TestClient(app)

    assert {"data.gate", "data.probe.auto"} <= set(whitelist_keys())
    assert default_settings()["data.gate"] == "0"
    assert default_settings()["data.probe.auto"] == "1"

    resp = tc.put("/api/local/settings",
                  json={"settings": {"data.gate": "1", "data.probe.auto": "0"}})
    assert resp.status_code == 200
    assert resp.json()["settings"]["data.gate"] == "1"
    assert settings.data.gate is True      # 进程内立即生效（门禁下一次判定就用新值）

    # 再关回去也要生效（不是只升不降）
    tc.put("/api/local/settings", json={"settings": {"data.gate": "0"}})
    assert settings.data.gate is False


def test_data_gate_env_wins_over_setting(monkeypatch, tmp_path: Path):
    """env 显式设置时 env 优先，避免设置页把运维的强制开关覆盖掉。"""
    from quant_desk.api.app import _apply_cached_switches

    monkeypatch.setenv("QD_DATA_GATE", "1")
    settings = SimpleNamespace(data=SimpleNamespace(gate=True))
    _apply_cached_switches(settings, {"settings": {"data.gate": "0"}})
    assert settings.data.gate is True


