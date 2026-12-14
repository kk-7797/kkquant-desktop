"""设置同步的本机兜底缓存（F09 / SYNC-SETTING-01）

6.2.9 的口径：设置权威在云端，合并方向恒为“云端覆盖本机”，不做冲突裁决，
不建队列、不写 sync_conflict、不占 outbox。本模块只负责三件事：

1. 把用户改过的白名单键值落到 ``local_profile.settings_json``（本机兜底，不是权威）；
2. 在云端不可用时把这份缓存交还给界面，并如实标 ``dirty`` / ``stale``；
3. 复用服务端同一套白名单校验，在出网之前先拦一次密钥类键与未知键——
   设置接口是整体 PUT，一旦把券商账号/密钥/BYOK 混进 payload，就是整包写进云端台账，
   事后无法证明没泄露（6.2.9.3）。服务端仍须独立校验（AC-15 判的是服务端 422）。

归属：缓存按 ``settings_owner`` 记当前归属（``GUEST`` 或 ``PERSON:<id>``）；
换账号或切模式后归属不一致就当作“没有本机缓存”，由云端重新水合，
避免把上一个用户的偏好套到新用户身上（6.2.9.9）。
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------- 白名单
# 表6-21 的设置项 + 现有代码在用的两个键（ui.mode / quant.trading_mode）。
# 键必须显式列出：`ui.table.*` 这类通配前缀单独放行，其余一律 422。
_ENUM_KEYS: dict[str, set[str]] = {
    "ui.mode": {"STANDARD", "PRO"},
    "quant.trading_mode": {"LIVE", "SIM"},
    "ui.theme": {"ink", "system", "dark", "light"},
    "ui.density": {"compact", "standard", "comfortable"},
}

_BOOL_KEYS = {"notify.advice", "notify.alert", "sync.memory", "sync.auto",
              # 数据能力层开关（KKQ-IMP-DATA-001 §19）：设置页可开关，本机持久化，
              # 重启后由引擎在 lifespan 里回读生效（env 显式设置时 env 优先）。
              # data.public_sources = 公共研究源（默认关，开启会出网抓公开接口）
              "data.gate", "data.probe.auto", "data.public_sources"}

_INT_KEYS: dict[str, tuple[int, int]] = {
    "sync.interval": (30, 86_400),
}

# 通配前缀：ui.table.<列> = 字符串（宽度/排序等），长度上限防把整段 JSON 塞进来
_PREFIX_KEYS = ("ui.table.",)
_PREFIX_VALUE_MAX = 200

DEFAULT_SETTINGS: dict[str, str] = {
    "ui.mode": "STANDARD",
    "quant.trading_mode": "SIM",
    "ui.theme": "ink",
    "ui.density": "standard",
    "notify.advice": "1",
    "notify.alert": "1",
    "sync.memory": "0",
    "sync.auto": "1",
    "sync.interval": "180",
    # 门禁默认关（与 DataConfig.gate 同口径）：升级后存量策略照旧能跑
    "data.gate": "0",
    # 启动预热探测默认开（对应 QD_DATA_PROBE_AUTO 默认 1）
    "data.probe.auto": "1",
    # 公共研究源默认关（对应 QD_DATA_PUBLIC_SOURCES 默认 0）：
    # 开启才出网，且需用户确认「仅本机自用、不得再分发」
    "data.public_sources": "0",
}

# 密钥类键：命中即拒（即使将来误加进白名单，这一层也先挡住）
_SECRET_KEY_RE = re.compile(
    r"(?i)(api[_-]?key|apikey|secret|token|passw|credential|byok|broker|密钥|券商账号)"
)

_TRUE_TOKENS = {"1", "true", "on", "yes", "y"}
_FALSE_TOKENS = {"0", "false", "off", "no", "n"}


class SettingsValidationError(ValueError):
    """白名单校验失败：整体拒绝，逐项回显键名（对应服务端 422）。"""

    def __init__(self, unknown: list[str], secret: list[str], invalid: list[dict[str, str]]):
        self.unknown = unknown
        self.secret = secret
        self.invalid = invalid
        parts: list[str] = []
        if unknown:
            parts.append(f"未知设置项：{', '.join(unknown)}")
        if secret:
            parts.append(f"不允许上云的密钥类设置项：{', '.join(secret)}")
        if invalid:
            parts.append(
                "取值不合法："
                + ", ".join(f"{item['key']}（{item['reason']}）" for item in invalid)
            )
        super().__init__("；".join(parts) or "设置项校验失败")

    @property
    def rejected_keys(self) -> list[str]:
        return self.unknown + self.secret + [item["key"] for item in self.invalid]


def whitelist_keys() -> list[str]:
    """给前端/运维看的白名单清单（通配前缀以 ``ui.table.*`` 形式返回）。"""
    fixed = sorted(set(_ENUM_KEYS) | _BOOL_KEYS | set(_INT_KEYS))
    return fixed + ["ui.table.*"]


def is_whitelisted(key: str) -> bool:
    return (
        key in _ENUM_KEYS
        or key in _BOOL_KEYS
        or key in _INT_KEYS
        or any(key.startswith(prefix) and key[len(prefix):] for prefix in _PREFIX_KEYS)
    )


def default_settings() -> dict[str, str]:
    return dict(DEFAULT_SETTINGS)


def normalize_value(key: str, value: Any) -> str:
    """把值归一成字符串（云端 sys_user_settings 就是键值字符串表）。"""
    if key in _BOOL_KEYS:
        token = value if isinstance(value, str) else ("1" if value is True else "0" if value is False else str(value))
        token = token.strip().lower()
        if token in _TRUE_TOKENS:
            return "1"
        if token in _FALSE_TOKENS:
            return "0"
        raise ValueError("只接受开/关（1/0、true/false）")
    if key in _INT_KEYS:
        low, high = _INT_KEYS[key]
        try:
            number = int(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"只接受 {low}–{high} 的整数") from exc
        if not low <= number <= high:
            raise ValueError(f"只接受 {low}–{high} 的整数")
        return str(number)
    if key in _ENUM_KEYS:
        token = str(value).strip()
        if token not in _ENUM_KEYS[key]:
            raise ValueError("只接受 " + " / ".join(sorted(_ENUM_KEYS[key])))
        return token
    if any(key.startswith(prefix) for prefix in _PREFIX_KEYS):
        token = str(value).strip()
        if not token:
            raise ValueError("不能为空")
        if len(token) > _PREFIX_VALUE_MAX:
            raise ValueError(f"长度不得超过 {_PREFIX_VALUE_MAX} 个字符")
        return token
    raise ValueError("不在白名单内")


def validate_settings(settings: dict[str, Any]) -> dict[str, str]:
    """校验并归一。任何一个键不合格都整体拒绝（不做“部分接受”）。"""
    if not isinstance(settings, dict):
        raise SettingsValidationError([], [], [{"key": "(请求体)", "reason": "settings 必须是对象"}])
    unknown: list[str] = []
    secret: list[str] = []
    invalid: list[dict[str, str]] = []
    normalized: dict[str, str] = {}
    for raw_key, raw_value in settings.items():
        key = str(raw_key)
        if _SECRET_KEY_RE.search(key):
            secret.append(key)
            continue
        if not is_whitelisted(key):
            unknown.append(key)
            continue
        try:
            normalized[key] = normalize_value(key, raw_value)
        except ValueError as exc:
            invalid.append({"key": key, "reason": str(exc)})
    if unknown or secret or invalid:
        raise SettingsValidationError(unknown, secret, invalid)
    return normalized


# ---------------------------------------------------------------- 存储
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def owner_key(owner_scope: str, owner_id: str) -> str:
    scope = (owner_scope or "GUEST").upper()
    if scope == "PERSON":
        return f"PERSON:{(owner_id or '').strip()}"
    return "GUEST"


def _ensure_row(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT guest_id FROM local_profile LIMIT 1").fetchone()
    if row:
        return str(row[0])
    import uuid

    guest_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO local_profile (guest_id, schema_version, created_at, last_mode) "
        "VALUES (?, 1, ?, 'GUEST')",
        (guest_id, _now()),
    )
    return guest_id


def _load_row(conn: sqlite3.Connection) -> dict[str, Any]:
    cur = conn.execute(
        "SELECT guest_id, settings_json, settings_updated_at, settings_synced_at, "
        "       settings_dirty, settings_owner FROM local_profile LIMIT 1"
    )
    row = cur.fetchone()
    if not row:
        return {}
    keys = [d[0] for d in cur.description]
    return dict(zip(keys, row, strict=False))


def read_cache(db_path: Path, owner_scope: str = "GUEST", owner_id: str = "") -> dict[str, Any]:
    """读本机缓存。缺失/归属不符时给默认值，并标 ``source`` 让界面知道这是兜底。"""
    conn = sqlite3.connect(str(db_path))
    try:
        if not _has_columns(conn):
            return _empty_cache(owner_scope, owner_id, source="no_schema")
        row = _load_row(conn)
    finally:
        conn.close()

    current_owner = owner_key(owner_scope, owner_id)
    stored_owner = str(row.get("settings_owner") or "")
    raw = row.get("settings_json")
    parsed: dict[str, str] = {}
    if raw:
        try:
            candidate = json.loads(raw)
            if isinstance(candidate, dict):
                parsed = {
                    str(k): str(v) for k, v in candidate.items()
                    if is_whitelisted(str(k)) and not _SECRET_KEY_RE.search(str(k))
                }
        except (TypeError, ValueError):
            parsed = {}

    owner_changed = bool(stored_owner) and stored_owner != current_owner
    settings = default_settings()
    # 归属不符＝上一账号的偏好：一个字都不能套到当前归属上（6.2.9.9 重新水合）
    if not owner_changed:
        settings.update(parsed)
    source = "cache" if raw and not owner_changed else ("owner_changed" if owner_changed else "empty")
    return {
        "settings": settings,
        "updatedAt": row.get("settings_updated_at"),
        "syncedAt": row.get("settings_synced_at"),
        # 归属不符 = 上一账号的缓存，不能当成本机兜底用，也不能继续累加 dirty
        "dirty": bool(row.get("settings_dirty")) and not owner_changed,
        "ownerKey": current_owner,
        "source": source,
    }


def _empty_cache(owner_scope: str, owner_id: str, source: str) -> dict[str, Any]:
    return {
        "settings": default_settings(),
        "updatedAt": None,
        "syncedAt": None,
        "dirty": False,
        "ownerKey": owner_key(owner_scope, owner_id),
        "source": source,
    }


def _has_columns(conn: sqlite3.Connection) -> bool:
    rows = conn.execute("PRAGMA table_info(local_profile)").fetchall()
    names = {row[1] for row in rows}
    return {"settings_json", "settings_owner"} <= names


def save_local(
    db_path: Path,
    settings: dict[str, Any],
    owner_scope: str = "GUEST",
    owner_id: str = "",
    *,
    dirty: bool = True,
) -> dict[str, Any]:
    """把用户改过的值写进本机缓存（立即生效），默认置 dirty=1 等云端确认。

    只接受白名单键；未知键与密钥类键抛 :class:`SettingsValidationError`。
    """
    normalized = validate_settings(settings)
    current_owner = owner_key(owner_scope, owner_id)
    conn = sqlite3.connect(str(db_path))
    try:
        if not _has_columns(conn):
            raise RuntimeError("本机库未迁移到 v13：缺少 local_profile.settings_json")
        _ensure_row(conn)
        row = _load_row(conn)
        merged = default_settings()
        if row.get("settings_owner") == current_owner and row.get("settings_json"):
            try:
                existing = json.loads(row["settings_json"])
                if isinstance(existing, dict):
                    merged.update({str(k): str(v) for k, v in existing.items()
                                   if is_whitelisted(str(k))})
            except (TypeError, ValueError):
                pass
        merged.update(normalized)
        conn.execute(
            "UPDATE local_profile SET settings_json = ?, settings_updated_at = ?, "
            "settings_dirty = ?, settings_owner = ?",
            (json.dumps(merged, ensure_ascii=False, sort_keys=True), _now(),
             1 if dirty else 0, current_owner),
        )
        conn.commit()
    finally:
        conn.close()
    return read_cache(db_path, owner_scope, owner_id)


def save_from_cloud(
    db_path: Path,
    settings: dict[str, Any],
    owner_scope: str = "GUEST",
    owner_id: str = "",
    *,
    synced_at: str | None = None,
) -> dict[str, Any]:
    """云端水合后整体覆盖本机缓存（云端为准），并清 dirty。

    云端返回的键仍走一遍白名单：服务端若把密钥类键带回来（例如旧数据），
    本机也不落盘、不展示。
    """
    candidate = {str(k): v for k, v in (settings or {}).items()
                 if is_whitelisted(str(k)) and not _SECRET_KEY_RE.search(str(k))}
    normalized: dict[str, str] = {}
    for key, value in candidate.items():
        try:
            normalized[key] = normalize_value(key, value)
        except ValueError:
            continue
    merged = default_settings()
    merged.update(normalized)
    current_owner = owner_key(owner_scope, owner_id)
    conn = sqlite3.connect(str(db_path))
    try:
        if not _has_columns(conn):
            raise RuntimeError("本机库未迁移到 v13：缺少 local_profile.settings_json")
        _ensure_row(conn)
        conn.execute(
            "UPDATE local_profile SET settings_json = ?, settings_updated_at = ?, "
            "settings_synced_at = ?, settings_dirty = 0, settings_owner = ?",
            (json.dumps(merged, ensure_ascii=False, sort_keys=True), _now(),
             synced_at or _now(), current_owner),
        )
        conn.commit()
    finally:
        conn.close()
    return read_cache(db_path, owner_scope, owner_id)


def mark_synced(
    db_path: Path,
    settings: dict[str, Any] | None = None,
    owner_scope: str = "GUEST",
    owner_id: str = "",
) -> dict[str, Any]:
    """云端 PUT 成功后清 dirty；带了云端回包值就以云端为准覆盖。"""
    if settings:
        return save_from_cloud(db_path, settings, owner_scope, owner_id)
    current_owner = owner_key(owner_scope, owner_id)
    conn = sqlite3.connect(str(db_path))
    try:
        if not _has_columns(conn):
            raise RuntimeError("本机库未迁移到 v13：缺少 local_profile.settings_json")
        _ensure_row(conn)
        conn.execute(
            "UPDATE local_profile SET settings_dirty = 0, settings_synced_at = ?, "
            "settings_owner = ? WHERE settings_owner = ? OR settings_owner = ''",
            (_now(), current_owner, current_owner),
        )
        conn.commit()
    finally:
        conn.close()
    return read_cache(db_path, owner_scope, owner_id)


def reset_settings(
    db_path: Path,
    owner_scope: str = "GUEST",
    owner_id: str = "",
) -> dict[str, Any]:
    """恢复默认只重置白名单内的键，不触碰券商账号/密钥（6.2.9.8）。"""
    return save_local(db_path, default_settings(), owner_scope, owner_id, dirty=True)
