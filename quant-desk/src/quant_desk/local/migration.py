"""SQLite schema 迁移：为游客态/登录态两态隔离加列 + 建新表。

按 ``PRAGMA user_version`` 递增执行：Store 的 ``executescript`` 用
``CREATE TABLE IF NOT EXISTS``，对已存在的库不会补列，所以老库必须走这里。

迁移内容：
- v1：``strategy`` 加 ``owner_scope`` + ``owner_id``；``memory`` / ``advice`` /
  ``strategy_backtest`` 加 ``owner_scope``；新建 ``local_profile`` / ``sync_outbox`` /
  ``local_audit``；``strategy`` 加 ``idx_strategy_scope`` 索引
- v2：``strategy_signal`` 加 ``owner_scope``（信号冲突检测按归属隔离，不然
  游客态的 pending 信号会参与登录态的反向冲突判定）
- v3：``advice`` 加 ``reject_reason``
- v4：新建 ``guest_adoption``（T22 游客数据导入的一次性凭据，同一账号只导一次）
- v5：``strategy`` 加 ``status_before_stop`` / ``version_before_stop``；新建
  ``remote_control_device`` / ``control_idempotency``（移动端远程启停 T11）
- v6（本次改名 + D3 转存前置）：``strategy`` 加 ``storage_state`` / ``cloud_id`` /
  ``rev`` / ``run_target``；``local_profile.last_mode`` 的旧值 ``GUEST`` 改写为
  ``STANDALONE``（**只改这张展示用的元数据表**，``owner_scope`` 的存储值不动——
  它有 190 处 SQL 字面量在引用，改值等于全局改 SQL，见 ``scope.py`` 的说明）
- v7：``advice`` / ``strategy_signal`` 加 ``owner_id``（账号级隔离）
- v8（双模式账本同步）：``sync_outbox`` 从占位死表升级为待补传队列，补
  ``event_type/client_order_id/channel/payload_json/owner_scope/owner_id/attempts/
  last_error`` 列 + ``idx_outbox_pending`` 索引（v1 建表语句同步带列，老库走 ALTER）
- v9：``sync_outbox`` 加 ``next_retry_at``（补传失败指数退避，窗口内的条目不再每轮重试）
- v10：``sync_outbox`` 加 ``skip_reason``（单条跳过：脏回执不再重试，可恢复）
- v11（数据域隔离）：``sync_outbox`` 加 ``strategy_id``——补传门控按"策略是否
  已转存"裁决，没有策略归属的历史行一律视为仅本机、不上传

注意：新建库的建表语句（``store._SCHEMA``）已自带这些列，迁移对新建库全部跳过；
改列定义时两侧都要改，否则新库与迁移后老库 schema 漂移。
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

logger = __import__("logging").getLogger(__name__)

_INDEX_TABLE_RE = re.compile(r"\bON\s+([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)

_MIGRATION_V1 = [
    "ALTER TABLE strategy ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'GUEST'",
    "ALTER TABLE strategy ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE memory ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'GUEST'",
    "ALTER TABLE advice ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'GUEST'",
    "ALTER TABLE strategy_backtest ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'GUEST'",
    "CREATE INDEX IF NOT EXISTS idx_strategy_scope ON strategy(owner_scope, owner_id)",
    """
    CREATE TABLE IF NOT EXISTS local_profile (
        guest_id       TEXT PRIMARY KEY,
        schema_version INTEGER NOT NULL,
        created_at     TEXT NOT NULL,
        last_mode      TEXT NOT NULL DEFAULT 'GUEST'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_outbox (
        id              TEXT PRIMARY KEY,
        table_name      TEXT NOT NULL,
        row_id          TEXT NOT NULL,
        op              TEXT NOT NULL,
        event_type      TEXT NOT NULL DEFAULT 'order_placed',
        client_order_id TEXT NOT NULL DEFAULT '',
        channel         TEXT NOT NULL DEFAULT '',
        payload_json    TEXT,
        owner_scope     TEXT NOT NULL DEFAULT 'GUEST',
        owner_id        TEXT NOT NULL DEFAULT '',
        attempts        INTEGER NOT NULL DEFAULT 0,
        last_error      TEXT,
        next_retry_at   TEXT,
        skip_reason     TEXT,
        created_at      TEXT NOT NULL,
        synced_at       TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS local_audit (
        id         TEXT PRIMARY KEY,
        actor      TEXT NOT NULL,
        action     TEXT NOT NULL,
        target     TEXT,
        created_at TEXT NOT NULL
    )
    """,
]

_MIGRATION_V2 = [
    "ALTER TABLE strategy_signal ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'GUEST'",
    "CREATE INDEX IF NOT EXISTS idx_signal_scope ON strategy_signal(owner_scope, symbol)",
]

_MIGRATION_V3 = [
    "ALTER TABLE advice ADD COLUMN reject_reason TEXT",
]

_MIGRATION_V4 = [
    """
    CREATE TABLE IF NOT EXISTS guest_adoption (
        person_id   TEXT PRIMARY KEY,
        adopted_at  TEXT NOT NULL,
        detail_json TEXT NOT NULL
    )
    """,
]

_MIGRATION_V5 = [
    "ALTER TABLE strategy ADD COLUMN status_before_stop TEXT",
    "ALTER TABLE strategy ADD COLUMN version_before_stop INTEGER",
    """
    CREATE TABLE IF NOT EXISTS remote_control_device (
        device_id    TEXT PRIMARY KEY,
        name         TEXT,
        public_key   TEXT NOT NULL,
        paired_at    TEXT NOT NULL,
        last_seen_at TEXT,
        revoked_at   TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS control_idempotency (
        idem_key     TEXT PRIMARY KEY,
        strategy_id  TEXT NOT NULL,
        action       TEXT NOT NULL,
        result_json  TEXT NOT NULL,
        created_at   TEXT NOT NULL
    )
    """,
]

_MIGRATION_V6 = [
    # D3（先转云端存储再跑）的状态位：默认全部本地，未转过存就选不了云端运行
    "ALTER TABLE strategy ADD COLUMN storage_state TEXT NOT NULL DEFAULT 'local_only'",
    "ALTER TABLE strategy ADD COLUMN cloud_id TEXT",
    "ALTER TABLE strategy ADD COLUMN rev INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE strategy ADD COLUMN run_target TEXT NOT NULL DEFAULT 'local'",
    # 展示用元数据表里的旧模式值：只改这里，owner_scope 存储值保持 GUEST/PERSON
    "UPDATE local_profile SET last_mode = 'STANDALONE' WHERE last_mode = 'GUEST'",
]

_MIGRATION_V7 = [
    # P2 债：advice 与 strategy_signal 此前只有 owner_scope，同一 sqlite 里所有
    # 登录账号的建议/信号全落在同一批 PERSON 行上（A 能看到 B 的建议，冲突检测
    # 会拿 B 的信号裁决 A）。补 owner_id 后新行一律带账号 id。
    # 迁移前的历史行 owner_id 为空串，过滤时按"无主历史行"对待（见
    # advice/store.py 的 _owner_clause），不会突然对老用户不可见。
    "ALTER TABLE advice ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE strategy_signal ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''",
]

_MIGRATION_V8 = [
    # 双模式账本同步：sync_outbox 从占位死表升级为真正的"待补传事件"队列。
    # 老的 v1 建表只有 id/table_name/row_id/op/created_at/synced_at，装不下
    # 成交回执 payload 与归属信息；新库由 _MIGRATION_V1 的建表语句直接带列，
    # 老库走这里 ALTER 补齐（列已存在的场景由 run_migration 统一跳过）。
    "ALTER TABLE sync_outbox ADD COLUMN event_type TEXT NOT NULL DEFAULT 'order_placed'",
    "ALTER TABLE sync_outbox ADD COLUMN client_order_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE sync_outbox ADD COLUMN channel TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE sync_outbox ADD COLUMN payload_json TEXT",
    "ALTER TABLE sync_outbox ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'GUEST'",
    "ALTER TABLE sync_outbox ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE sync_outbox ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE sync_outbox ADD COLUMN last_error TEXT",
    "CREATE INDEX IF NOT EXISTS idx_outbox_pending ON sync_outbox(synced_at, created_at)",
]

_MIGRATION_V9 = [
    # 补传指数退避：此前失败即每轮全量重试，云端长时间不可达时会一直打同一批。
    # 失败时写 next_retry_at（1/3/9/27/60 分钟封顶），待补传查询只在窗口到期后
    # 才把它交出去；NULL = 立即可补（新行、以及 v9 之前的历史行）。
    "ALTER TABLE sync_outbox ADD COLUMN next_retry_at TEXT",
    "CREATE INDEX IF NOT EXISTS idx_outbox_retry ON sync_outbox(next_retry_at)",
]

_MIGRATION_V10 = [
    # 单条跳过：确实无法入账的脏回执（payload 损坏 / 用户明确不要补传的单）标记
    # 后不再参与每轮重试，避免失败计数被它们反复刷高；skip_reason 非空 = 已跳过，
    # 置回 NULL 即恢复补传。有界列，不加索引（跳过是极少数，全表过滤即可）。
    "ALTER TABLE sync_outbox ADD COLUMN skip_reason TEXT",
]

_MIGRATION_V11 = [
    # 数据域隔离（2026-11-24）：补传不再"有单就传"，而是按策略的 storage_state 裁决。
    # 交易回执入队时带上产生它的本机策略 id，前端补传前据此过滤：
    # local_only 的策略、以及拿不到策略归属的历史行，一律只留本机、不上传。
    # 默认空串 = 无策略归属，按最保守的"仅本机"处理，不让历史行意外出境。
    "ALTER TABLE sync_outbox ADD COLUMN strategy_id TEXT NOT NULL DEFAULT ''",
    "CREATE INDEX IF NOT EXISTS idx_outbox_strategy ON sync_outbox(strategy_id, synced_at)",
]

_MIGRATIONS: dict[int, list[str]] = {
    1: _MIGRATION_V1, 2: _MIGRATION_V2, 3: _MIGRATION_V3, 4: _MIGRATION_V4,
    5: _MIGRATION_V5, 6: _MIGRATION_V6, 7: _MIGRATION_V7, 8: _MIGRATION_V8,
    9: _MIGRATION_V9, 10: _MIGRATION_V10, 11: _MIGRATION_V11,
}
_LATEST_VERSION = max(_MIGRATIONS)


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row[0] > 0


def run_migration(db_path: Path) -> int:
    """执行迁移，返回迁移后的 ``user_version``。

    幂等：已应用的版本不会重复执行；在同一版本内 ALTER 的列已存在时跳过
    （``_SCHEMA`` 已带该列的新建库会走到这里）。
    """
    conn = sqlite3.connect(str(db_path))
    try:
        current_version = conn.execute("PRAGMA user_version").fetchone()[0]
        for version in sorted(_MIGRATIONS):
            if current_version >= version:
                continue
            for stmt in _MIGRATIONS[version]:
                stmt_stripped = stmt.strip()
                if stmt_stripped.startswith("ALTER TABLE"):
                    # ALTER TABLE <t> ADD COLUMN <col> ...：列名在 parts[5]，
                    # parts[4] 是关键字 COLUMN。取错会拿 "COLUMN" 去比 schema，
                    # 判定成"列不存在"→ 对已带该列的新库直接 duplicate column。
                    parts = stmt_stripped.split()
                    table = parts[2]
                    column = parts[5]
                    if not _table_exists(conn, table):
                        # 更老的库可能整张表都没有：交给 Store 的
                        # CREATE TABLE IF NOT EXISTS 建（_SCHEMA 已带该列），
                        # 别让启动卡在 "no such table"。
                        logger.debug("跳过 ALTER：表 %s 不存在", table)
                        continue
                    if _column_exists(conn, table, column):
                        logger.debug("跳过 ALTER： %s.%s 列已存在", table, column)
                        continue
                if stmt_stripped.startswith("CREATE INDEX"):
                    # 索引依附的表可能还没建（更老的库）：PRAGMA 查过再建，
                    # 否则启动卡在 "no such table: main.strategy_signal"。
                    match = _INDEX_TABLE_RE.search(stmt_stripped)
                    if match and not _table_exists(conn, match.group(1)):
                        logger.debug("跳过 CREATE INDEX：表 %s 不存在", match.group(1))
                        continue
                if stmt_stripped.startswith("UPDATE"):
                    # 值迁移（如 local_profile.last_mode）依附的表可能不存在：
                    # 与 ALTER 同理，宁可跳过也不要让启动卡在 "no such table"。
                    table = stmt_stripped.split()[1]
                    if not _table_exists(conn, table):
                        logger.debug("跳过 UPDATE：表 %s 不存在", table)
                        continue
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version = {version}")
            conn.commit()
            logger.info("迁移 v%s 已应用", version)
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
