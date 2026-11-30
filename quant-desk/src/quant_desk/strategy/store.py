"""策略存储层（sqlite3，复用 quant_desk.sqlite3）。"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from ..data.manifest import infer_manifest, normalize_manifest
from ..data.schema import ensure_data_tables
from .models import Strategy, StrategyBacktest, StrategyCreate, StrategyUpdate, StrategyVersion

__all__ = ["StrategyStore"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS strategy (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    description   TEXT,
    code          TEXT NOT NULL,
    params_json   TEXT,
    status        TEXT NOT NULL DEFAULT 'draft',
    version       INTEGER NOT NULL DEFAULT 1,
    explanation   TEXT,
    tags_json     TEXT,
    source        TEXT NOT NULL DEFAULT 'octop',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    owner_scope   TEXT NOT NULL DEFAULT 'GUEST',
    owner_id      TEXT NOT NULL DEFAULT '',
    status_before_stop  TEXT,
    version_before_stop INTEGER,
    -- D3 转存前置：local_only（只在本地）/ cloud_linked（已转云端存储）
    storage_state TEXT NOT NULL DEFAULT 'local_only',
    -- 云端主键与版本号：转存时本机版本作为云端初版 rev=1
    cloud_id      TEXT,
    rev           INTEGER NOT NULL DEFAULT 0,
    -- 运行位置（策略级，不是会话模式）：local / cloud；cloud 仅当 storage_state=cloud_linked
    run_target    TEXT NOT NULL DEFAULT 'local'
);
CREATE TABLE IF NOT EXISTS strategy_version (
    strategy_id   TEXT NOT NULL REFERENCES strategy(id),
    version       INTEGER NOT NULL,
    code          TEXT NOT NULL,
    params_json   TEXT,
    created_at    TEXT NOT NULL,
    PRIMARY KEY (strategy_id, version)
);
CREATE TABLE IF NOT EXISTS strategy_backtest (
    id            TEXT PRIMARY KEY,
    strategy_id   TEXT NOT NULL REFERENCES strategy(id),
    market        TEXT NOT NULL,
    code          TEXT NOT NULL,
    count         INTEGER NOT NULL,
    result_json   TEXT,
    created_at    TEXT NOT NULL,
    owner_scope   TEXT NOT NULL DEFAULT 'GUEST'
);
CREATE TABLE IF NOT EXISTS remote_control_device (
    device_id    TEXT PRIMARY KEY,
    name         TEXT,
    public_key   TEXT NOT NULL,
    paired_at    TEXT NOT NULL,
    last_seen_at TEXT,
    revoked_at   TEXT
);
CREATE TABLE IF NOT EXISTS control_idempotency (
    idem_key     TEXT PRIMARY KEY,
    strategy_id  TEXT NOT NULL,
    action       TEXT NOT NULL,
    result_json  TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_strategy_status ON strategy(status);
CREATE INDEX IF NOT EXISTS idx_backtest_strategy ON strategy_backtest(strategy_id);
CREATE INDEX IF NOT EXISTS idx_control_idem_created ON control_idempotency(created_at);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class StrategyStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        # 数据契约表由 v15 迁移建；单测/老库直接 new StrategyStore 时也要可用，
        # ensure_data_tables 是幂等的 CREATE IF NOT EXISTS。
        ensure_data_tables(self._conn)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def create(self, req: StrategyCreate, *,
               owner_scope: str = "GUEST", owner_id: str = "") -> Strategy:
        sid = f"strat-{uuid.uuid4().hex[:12]}"
        now = _now()
        # 契约先校验再落库：坏契约不能留一条插了一半的记录
        manifest = normalize_manifest(req.data_requirements, params=req.params)
        self._conn.execute(
            "INSERT INTO strategy (id,name,description,code,params_json,"
            "status,version,explanation,tags_json,source,created_at,updated_at,"
            "owner_scope,owner_id) "
            "VALUES (?,?,?,?,?,?,1,?,?,?,?,?,?,?)",
            (sid, req.name, req.description, req.code,
             json.dumps(req.params, ensure_ascii=False),
             "draft", req.explanation, json.dumps(req.tags, ensure_ascii=False),
             req.source, now, now, owner_scope, owner_id))
        self._save_version(sid, 1, req.code, req.params, manifest)
        self._conn.commit()
        return self.get(sid)  # type: ignore[return-value]

    def get(self, strategy_id: str) -> Strategy | None:
        row = self._conn.execute(
            "SELECT * FROM strategy WHERE id=?", (strategy_id,)).fetchone()
        if row is None:
            return None
        strategy = _row_to_strategy(row)
        manifest = self.get_requirements(strategy_id, strategy.version)
        return strategy.model_copy(update={
            "data_requirements": manifest or infer_manifest(
                strategy.code, strategy.params)})

    def get_owner(self, strategy_id: str) -> tuple[str, str] | None:
        """取策略归属 (owner_scope, owner_id)；不存在返回 None。"""
        row = self._conn.execute(
            "SELECT owner_scope, owner_id FROM strategy WHERE id=?",
            (strategy_id,)).fetchone()
        if row is None:
            return None
        return (row["owner_scope"], row["owner_id"])

    def record_stop(self, strategy_id: str, from_status: str, version: int) -> bool:
        """STOP：同一事务里记前状态/版本并置为 stopped（避免两段写中间态）。"""
        now = _now()
        cur = self._conn.execute(
            "UPDATE strategy SET status_before_stop=?, version_before_stop=?, "
            "status='stopped', updated_at=? WHERE id=? AND status=?",
            (from_status, version, now, strategy_id, from_status))
        self._conn.commit()
        return cur.rowcount > 0

    def start_from_stopped(self, strategy_id: str, target: str) -> bool:
        """START：仅允许 stopped → target；前状态保留，供下次停启继续用。"""
        cur = self._conn.execute(
            "UPDATE strategy SET status=?, updated_at=? WHERE id=? AND status='stopped'",
            (target, _now(), strategy_id))
        self._conn.commit()
        return cur.rowcount > 0

    def get_idempotent(self, idem_key: str, *, max_age_seconds: float) -> dict | None:
        """读幂等结果；超过窗口视为未命中并清掉旧记录。"""
        row = self._conn.execute(
            "SELECT result_json, created_at FROM control_idempotency WHERE idem_key=?",
            (idem_key,)).fetchone()
        if row is None:
            return None
        try:
            age = (datetime.now() - datetime.fromisoformat(row["created_at"])).total_seconds()
        except (ValueError, TypeError):
            age = max_age_seconds + 1
        if age > max_age_seconds:
            self._conn.execute(
                "DELETE FROM control_idempotency WHERE idem_key=?", (idem_key,))
            self._conn.commit()
            return None
        return _safe_json(row["result_json"])

    def save_idempotent(self, idem_key: str, strategy_id: str,
                        action: str, result: dict) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO control_idempotency "
            "(idem_key, strategy_id, action, result_json, created_at) VALUES (?,?,?,?,?)",
            (idem_key, strategy_id, action,
             json.dumps(result, ensure_ascii=False), _now()))
        self._conn.commit()

    def list(self, *, status: str | None = None,
             tag: str | None = None,
             owner_scope: str | None = None,
             owner_id: str | None = None) -> list[Strategy]:
        sql = "SELECT * FROM strategy WHERE 1=1"
        params: list[Any] = []
        if status:
            sql += " AND status=?"
            params.append(status)
        if owner_scope:
            # PERSON 行必须带 owner_id：缺 id 时 query 不能退化成"所有账号的行"，
            # 宁可返回空（API 层的 get_owner_context 已 fail-closed，这里再兜一层）
            if owner_scope != "GUEST" and not owner_id:
                return []
            sql += " AND owner_scope=?"
            params.append(owner_scope)
            if owner_id:
                sql += " AND owner_id=?"
                params.append(owner_id)
        rows = self._conn.execute(sql + " ORDER BY updated_at DESC", params).fetchall()
        items = [_row_to_strategy(r) for r in rows]
        manifests = self._requirements_for_many([(s.id, s.version) for s in items])
        items = [s.model_copy(update={
            "data_requirements": manifests.get((s.id, s.version))
            or infer_manifest(s.code, s.params)}) for s in items]
        if tag:
            items = [s for s in items if tag in s.tags]
        return items

    def update(self, strategy_id: str, req: StrategyUpdate) -> Strategy | None:
        existing = self.get(strategy_id)
        if existing is None:
            return None
        fields: list[str] = []
        params: list[Any] = []
        new_code = req.code if req.code is not None else existing.code
        new_params = req.params if req.params is not None else existing.params
        if req.params is not None and not req.replace_params:
            # 增量合并：只改一个参数不能把 template / assumptions 一起冲掉
            new_params = {**(existing.params or {}), **req.params}
        new_version = existing.version

        if req.code is not None:
            fields.append("code=?")
            params.append(req.code)
            new_version = existing.version + 1
            fields.append("version=?")
            params.append(new_version)
        if req.params is not None:
            fields.append("params_json=?")
            params.append(json.dumps(new_params, ensure_ascii=False))
        if req.name is not None:
            fields.append("name=?")
            params.append(req.name)
        if req.description is not None:
            fields.append("description=?")
            params.append(req.description)
        if req.explanation is not None:
            fields.append("explanation=?")
            params.append(req.explanation)
        if req.tags is not None:
            fields.append("tags_json=?")
            params.append(json.dumps(req.tags, ensure_ascii=False))
        if req.status is not None:
            fields.append("status=?")
            params.append(req.status)
        # 契约：显式传了就校验；没传但代码/参数变了要跟着走——
        # 推断出来的契约（inferred）必须按新参数重算窗口，否则改大慢线后
        # 仍用旧窗口，策略一启动就报「窗口不足」。
        manifest: dict[str, Any] | None = None
        current = existing.data_requirements or {}
        if req.data_requirements is not None:
            manifest = normalize_manifest(req.data_requirements, params=new_params)
        elif req.code is not None:
            manifest = (infer_manifest(new_code, new_params)
                        if current.get("inferred") or not current
                        else dict(current))
        elif req.params is not None and current.get("inferred"):
            manifest = infer_manifest(new_code, new_params)
        if not fields and manifest is None:
            return existing
        fields.append("updated_at=?")
        params.append(_now())
        params.append(strategy_id)
        self._conn.execute(
            f"UPDATE strategy SET {', '.join(fields)} WHERE id=?", params)
        if req.code is not None:
            self._save_version(strategy_id, new_version, new_code, new_params, manifest)
        elif manifest is not None:
            self._save_requirements(strategy_id, existing.version, manifest)
        self._conn.commit()
        return self.get(strategy_id)

    def link_to_cloud(self, strategy_id: str, cloud_id: str,
                      rev: int = 1) -> Strategy | None:
        """把本机策略登记为"云端已有副本"（D3 转存前置的落状态半步）。

        只写状态，**不做上传**：上传（调云端 `/quant/strategy` 的 add/edit）必须由
        用户在显式确认"策略代码将上传并保存在云端"之后触发，属 P3。这里负责的是
        转存成功之后的记账，保证 ``run_target=cloud`` 有据可依而不是指向空记录。

        幂等：同一个 ``cloud_id`` 重复登记不改 ``rev``（用户连点两次"转存"不该把
        版本号刷上去）；换成另一个 ``cloud_id`` 才更新。

        P5：同时把这条策略的 ``sync_state`` 对齐——``synced_rev`` 记下"云端当前拿到
        的是哪个修订号"，``local_rev`` 只升不降。没有这一步，下次转存无法判断
        "云端副本是否已被别的设备推高"，版本冲突就发现不了。
        """
        existing = self.get(strategy_id)
        if existing is None:
            return None
        if not str(cloud_id or "").strip():
            raise ValueError("cloud_id 不能为空：没有云端记录就不算转存")
        if existing.storage_state == "cloud_linked" and existing.cloud_id == cloud_id:
            return existing
        linked_rev = max(1, int(rev))
        self._conn.execute(
            "UPDATE strategy SET storage_state='cloud_linked', cloud_id=?, "
            "rev=?, updated_at=? WHERE id=?",
            (cloud_id, linked_rev, _now(), strategy_id))
        # 老库/单测里可能还没跑过 v11 迁移（没有 sync_state）：这只是记账的附加项，
        # 缺表不该让"云端已保存"的转存结果整条失败。
        has_state = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_state'"
        ).fetchone() is not None
        if has_state:
            owner_info = self.get_owner(strategy_id) or ("GUEST", "")
            self._conn.execute(
            """
            INSERT INTO sync_state
                (table_name, row_id, owner_scope, owner_id, local_rev, synced_rev,
                 last_pushed_at)
            VALUES ('strategy', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(table_name, row_id, owner_scope, owner_id) DO UPDATE SET
                local_rev = MAX(sync_state.local_rev, excluded.local_rev),
                synced_rev = excluded.synced_rev,
                last_pushed_at = excluded.last_pushed_at
            """,
            (strategy_id, owner_info[0], owner_info[1] or "",
             linked_rev, linked_rev, _now()),
        )
        self._conn.commit()
        return self.get(strategy_id)

    def unlink_from_cloud(self, strategy_id: str) -> Strategy | None:
        """取消转存：把策略退回"只在本机"（D3 的反向动作）。

        只改本机状态，**不删云端副本**：云端那份可能已被网页端引用或正在跑，
        删不删应由用户在网页端显式决定；这里只保证"本机不再把它当云端副本"。

        连带处理 ``run_target``：云端副本没了，``cloud`` 运行位置就没有落点，
        必须回落到 ``local``，否则会留下一条指向不存在副本的运行意图。
        """
        existing = self.get(strategy_id)
        if existing is None:
            return None
        if existing.storage_state != "cloud_linked" and not existing.cloud_id:
            # 已经是 local_only：保持幂等，不要无谓更新 updated_at
            return existing
        self._conn.execute(
            "UPDATE strategy SET storage_state='local_only', cloud_id=NULL, rev=0, "
            "run_target='local', updated_at=? WHERE id=?",
            (_now(), strategy_id))
        self._conn.commit()
        return self.get(strategy_id)

    def _save_version(self, strategy_id: str, version: int,
                      code: str, params: dict,
                      manifest: dict[str, Any] | None = None) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO strategy_version "
            "(strategy_id,version,code,params_json,created_at) VALUES (?,?,?,?,?)",
            (strategy_id, version, code,
             json.dumps(params, ensure_ascii=False), _now()))
        if manifest is not None:
            self._save_requirements(strategy_id, version, manifest)

    def _save_requirements(self, strategy_id: str, version: int,
                           manifest: dict[str, Any]) -> None:
        self._conn.execute(
            "INSERT INTO strategy_data_req "
            "(strategy_id,version,manifest_json,checked_at,check_result) "
            "VALUES (?,?,?,?,?) "
            "ON CONFLICT(strategy_id,version) DO UPDATE SET "
            "manifest_json=excluded.manifest_json",
            (strategy_id, version, json.dumps(manifest, ensure_ascii=False),
             None, None))

    def get_requirements(self, strategy_id: str, version: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT manifest_json FROM strategy_data_req "
            "WHERE strategy_id=? AND version=?",
            (strategy_id, version)).fetchone()
        return _safe_json(row["manifest_json"]) if row else None

    def _requirements_for_many(
            self, keys: list[tuple[str, int]]) -> dict[tuple[str, int], dict[str, Any]]:
        if not keys:
            return {}
        ids = list(dict.fromkeys(k[0] for k in keys))
        placeholders = ",".join("?" for _ in ids)
        rows = self._conn.execute(
            f"SELECT strategy_id, version, manifest_json FROM strategy_data_req "
            f"WHERE strategy_id IN ({placeholders})", ids).fetchall()
        wanted = set(keys)
        return {(str(r["strategy_id"]), int(r["version"])): _safe_json(r["manifest_json"])
                for r in rows if (str(r["strategy_id"]), int(r["version"])) in wanted}

    def record_requirement_check(
            self, strategy_id: str, version: int,
            result: dict[str, Any]) -> None:
        """把最近一次体检结果记到契约行；只更新已存在的版本，不新建。"""
        self._conn.execute(
            "UPDATE strategy_data_req SET checked_at=?, check_result=? "
            "WHERE strategy_id=? AND version=?",
            (str(result.get("checkedAt") or _now()),
             json.dumps(result, ensure_ascii=False, default=str),
             strategy_id, version))
        self._conn.commit()

    def list_versions(self, strategy_id: str) -> list[StrategyVersion]:
        rows = self._conn.execute(
            "SELECT * FROM strategy_version WHERE strategy_id=? ORDER BY version DESC",
            (strategy_id,)).fetchall()
        items = [_row_to_version(r) for r in rows]
        manifests = self._requirements_for_many(
            [(strategy_id, v.version) for v in items])
        return [v.model_copy(update={
            "data_requirements": manifests.get((strategy_id, v.version)) or {}})
            for v in items]

    def get_version(self, strategy_id: str, version: int) -> StrategyVersion | None:
        row = self._conn.execute(
            "SELECT * FROM strategy_version WHERE strategy_id=? AND version=?",
            (strategy_id, version)).fetchone()
        if row is None:
            return None
        item = _row_to_version(row)
        return item.model_copy(update={
            "data_requirements": self.get_requirements(strategy_id, version) or {}})

    def rollback(self, strategy_id: str, version: int) -> Strategy | None:
        row = self._conn.execute(
            "SELECT * FROM strategy_version WHERE strategy_id=? AND version=?",
            (strategy_id, version)).fetchone()
        if row is None:
            return None
        # 契约随版本回滚：否则 v2 的代码会拿着 v5 声明的数据需求跑
        manifest = self.get_requirements(strategy_id, version)
        return self.update(strategy_id, StrategyUpdate(
            code=row["code"],
            params=json.loads(row["params_json"] or "{}"),
            status="draft",
            data_requirements=manifest or {}))

    def save_backtest(self, strategy_id: str, market: str, code: str,
                      count: int, result: dict,
                      owner_scope: str = "GUEST") -> StrategyBacktest:
        bid = f"bt-{uuid.uuid4().hex[:12]}"
        now = _now()
        self._conn.execute(
            "INSERT INTO strategy_backtest (id,strategy_id,market,code,count,"
            "result_json,created_at,owner_scope) VALUES (?,?,?,?,?,?,?,?)",
            (bid, strategy_id, market, code, count,
             json.dumps(result, ensure_ascii=False, default=str), now, owner_scope))
        self._conn.commit()
        return StrategyBacktest(id=bid, strategy_id=strategy_id, market=market,
                                code=code, count=count, result=result, created_at=now)

    def list_backtests(self, strategy_id: str,
                       owner_scope: str | None = None) -> list[StrategyBacktest]:
        sql = "SELECT * FROM strategy_backtest WHERE strategy_id=?"
        params: list[Any] = [strategy_id]
        if owner_scope:
            sql += " AND owner_scope=?"
            params.append(owner_scope)
        rows = self._conn.execute(
            sql + " ORDER BY created_at DESC", params).fetchall()
        return [StrategyBacktest(
            id=r["id"], strategy_id=r["strategy_id"], market=r["market"],
            code=r["code"], count=r["count"],
            result=json.loads(r["result_json"] or "{}"),
            created_at=r["created_at"]) for r in rows]

    def delete(self, strategy_id: str,
               owner_scope: str | None = None) -> bool:
        sql = "DELETE FROM strategy WHERE id=?"
        params: list[Any] = [strategy_id]
        if owner_scope:
            sql += " AND owner_scope=?"
            params.append(owner_scope)
        cur = self._conn.execute(sql, params)
        self._conn.execute("DELETE FROM strategy_version WHERE strategy_id=?",
                           (strategy_id,))
        self._conn.execute("DELETE FROM strategy_backtest WHERE strategy_id=?",
                           (strategy_id,))
        self._conn.execute("DELETE FROM strategy_data_req WHERE strategy_id=?",
                           (strategy_id,))
        self._conn.commit()
        return cur.rowcount > 0


def _row_to_strategy(row: sqlite3.Row) -> Strategy:
    keys = row.keys()
    return Strategy(
        id=row["id"], name=row["name"], description=row["description"] or "",
        code=row["code"],
        params=_safe_json(row["params_json"]),
        status=row["status"], version=row["version"],
        explanation=row["explanation"] or "",
        tags=_safe_json(row["tags_json"]),
        source=row["source"],
        created_at=row["created_at"], updated_at=row["updated_at"],
        status_before_stop=(
            row["status_before_stop"] if "status_before_stop" in keys else None),
        version_before_stop=(
            row["version_before_stop"] if "version_before_stop" in keys else None),
        # v6 之前的库没有这四列：读到老库时按"只在本地、未转存"兜底
        storage_state=(row["storage_state"] if "storage_state" in keys else "local_only") or "local_only",
        cloud_id=(row["cloud_id"] if "cloud_id" in keys else None),
        rev=(row["rev"] if "rev" in keys else 0) or 0,
        run_target=(row["run_target"] if "run_target" in keys else "local") or "local")


def _row_to_version(row: sqlite3.Row) -> StrategyVersion:
    return StrategyVersion(
        strategy_id=row["strategy_id"], version=row["version"],
        code=row["code"], params=_safe_json(row["params_json"]),
        created_at=row["created_at"])


def _safe_json(raw: str | None) -> Any:
    if not raw:
        return {} if raw is not None else []
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return {}
