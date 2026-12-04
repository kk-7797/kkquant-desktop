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
- v12（双模式同步元数据）：新建 ``sync_state`` / ``sync_cursor`` / ``sync_conflict``
  （三者都按 ``owner_scope + owner_id`` 归属隔离，``sync_cursor`` 的主键是
  ``(stream, owner_scope, owner_id)``——只按 stream 做主键会让 A 账号的游标
  被 B 账号推进）；``sync_outbox`` 加 ``biz_key`` / ``rev`` / ``payload_hash`` /
  ``blocked_reason``，并回填存量行的 biz_key 与 payload_hash
- v13（冲突裁决）：``sync_conflict`` 加 ``local_payload`` / ``cloud_payload``
  ——6.2.7.2 要求"保存双方快照"：只留 hash 时裁决界面无从展示差异，
  "采用云端"也拿不到当时那份快照（它可能已被下一次拉取覆盖）
- v14（设置本机兜底）：``local_profile`` 加 settings_* 五列
- v15（数据能力层）：新建 ``data_capability`` / ``data_probe_run`` /
  ``data_quality_event`` / ``bar_daily`` / ``adj_factor`` / ``data_gap`` /
  ``strategy_data_req``——P0 先只用前两张，其余按实施计划 KKQ-IMP-DATA-001
  一次建好，避免 P1–P3 每加一张表就升一次版本号
- v16（文件导入）：新建 ``data_file_dataset`` / ``data_record``——P2b 的
  CSV/Parquet 导入登记与解析行；payload 存 JSON，避免财务/板块列变化时改表
- v17（派生数据）：新建 ``data_derived``——P3 的证券画像/涨跌停池/复权因子，
  按 ``rule_version`` 隔离，规则升级不覆盖旧结果
- v18（信号台账费用）：``strategy_signal`` 加执行账户/成交价/成交金额/佣金/
  印花税/过户费/费用合计/费用来源/费率快照——原来只有数量与参考价，台账
  看不出这笔成交扣了多少钱，也无法区分不同账户的费率

历史说明：v11 曾经按"同步元数据"实现过（另一条开发线），合并时统一让位给
数据域隔离的 ``strategy_id``，本机那套内容整体顺延到 v12–v14。``run_migration``
末尾的 ``_repair`` 会按列存在性补缺，所以"已按老编号迁到 13、但缺 strategy_id"
的库也能自愈。

注意：新建库的建表语句（``store._SCHEMA``）已自带这些列，迁移对新建库全部跳过；
改列定义时两侧都要改，否则新库与迁移后老库 schema 漂移。
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from ..data.schema import DATA_TABLES, DERIVED_TABLES, FILE_TABLES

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
        strategy_id     TEXT NOT NULL DEFAULT '',
        biz_key         TEXT NOT NULL DEFAULT '',
        rev             INTEGER NOT NULL DEFAULT 0,
        payload_hash    TEXT,
        blocked_reason  TEXT,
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

_MIGRATION_V12 = [
    # 同步元数据三张表：状态位（谁改到了哪一版）、游标（拉到哪个 seq）、冲突（谁跟谁不一致）。
    # 归属字段进主键/索引：同一台机器上多个登录账号共用一个 sqlite，缺了 owner 维度
    # 就会出现"B 账号拉了数据把 A 账号游标推走"或"A 看到 B 的冲突"。
    """
    CREATE TABLE IF NOT EXISTS sync_state (
        table_name     TEXT NOT NULL,
        row_id         TEXT NOT NULL,
        owner_scope    TEXT NOT NULL DEFAULT 'GUEST',
        owner_id       TEXT NOT NULL DEFAULT '',
        local_rev      INTEGER NOT NULL DEFAULT 0,
        synced_rev     INTEGER NOT NULL DEFAULT 0,
        payload_hash   TEXT,
        server_seq     INTEGER,
        last_pushed_at TEXT,
        last_pulled_at TEXT,
        deleted_at     TEXT,
        PRIMARY KEY (table_name, row_id, owner_scope, owner_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_cursor (
        stream      TEXT NOT NULL,
        owner_scope TEXT NOT NULL DEFAULT 'GUEST',
        owner_id    TEXT NOT NULL DEFAULT '',
        last_seq    INTEGER NOT NULL DEFAULT 0,
        updated_at  TEXT NOT NULL,
        PRIMARY KEY (stream, owner_scope, owner_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_conflict (
        id          TEXT PRIMARY KEY,
        table_name  TEXT NOT NULL,
        row_id      TEXT NOT NULL,
        owner_scope TEXT NOT NULL DEFAULT 'GUEST',
        owner_id    TEXT NOT NULL DEFAULT '',
        kind        TEXT NOT NULL,
        local_rev   INTEGER,
        cloud_rev   INTEGER,
        local_hash  TEXT,
        cloud_hash  TEXT,
        created_at  TEXT NOT NULL,
        resolved_at TEXT,
        resolution  TEXT,
        resolved_by TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sync_conflict_owner"
    " ON sync_conflict (owner_scope, owner_id, resolved_at)",
    "CREATE INDEX IF NOT EXISTS idx_sync_state_pending"
    " ON sync_state (owner_scope, owner_id, synced_rev)",
    # outbox 扩展列：通用幂等键 / 修订号 / 内容摘要 / 不可自愈阻塞原因
    "ALTER TABLE sync_outbox ADD COLUMN biz_key TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE sync_outbox ADD COLUMN rev INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE sync_outbox ADD COLUMN payload_hash TEXT",
    "ALTER TABLE sync_outbox ADD COLUMN blocked_reason TEXT",
    "UPDATE sync_outbox SET biz_key = client_order_id WHERE biz_key = ''",
]


_MIGRATION_V13 = [
    # 冲突要"保存双方快照"（6.2.7.2 步骤 2）：只存 hash 无法在裁决界面展示差异，
    # 也无法执行"采用云端"（那时云端快照可能已被下一次拉取覆盖）。
    "ALTER TABLE sync_conflict ADD COLUMN local_payload TEXT",
    "ALTER TABLE sync_conflict ADD COLUMN cloud_payload TEXT",
]


def _post_v12(conn: sqlite3.Connection) -> None:
    """v12 补数：payload_hash 无法在 SQL 里算（sqlite 无 sha256），用 Python 回填。

    - outbox：payload_hash = sha256(payload_json)，payload 为空的保持 NULL；
    - strategy：建 sync_state，local_rev = rev；已转存（cloud_linked）的行
      synced_rev = rev，未转存的 synced_rev = 0（视作只在本地）。
    不删除任何历史行。
    """
    import hashlib

    rows = conn.execute(
        "SELECT id, payload_json FROM sync_outbox WHERE payload_hash IS NULL").fetchall()
    for row in rows:
        payload = row[1]
        if payload is None:
            continue
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        conn.execute("UPDATE sync_outbox SET payload_hash = ? WHERE id = ?",
                     (digest, row[0]))

    if _table_exists(conn, "strategy"):
        conn.execute(
            """
            INSERT OR IGNORE INTO sync_state
                (table_name, row_id, owner_scope, owner_id, local_rev, synced_rev)
            SELECT 'strategy', id, owner_scope, COALESCE(owner_id, ''), COALESCE(rev, 0),
                   CASE WHEN COALESCE(storage_state, 'local_only') = 'cloud_linked'
                        THEN COALESCE(rev, 0) ELSE 0 END
              FROM strategy
            """
        )
    conn.commit()


_MIGRATION_V14 = [
    # F09 设置同步的本机兜底（6.2.9.4“本机落点 settings_json”）：
    # 设置权威在云端，本机只留一份缓存，云端不可用时界面继续用这份值。
    # settings_owner 记"这份缓存属于哪个归属"，换账号/切模式后不沿用上一归属的值
    # （6.2.9.9 明确要求重新水合，不得沿用上一归属的缓存）。
    "ALTER TABLE local_profile ADD COLUMN settings_json TEXT",
    "ALTER TABLE local_profile ADD COLUMN settings_updated_at TEXT",
    "ALTER TABLE local_profile ADD COLUMN settings_synced_at TEXT",
    "ALTER TABLE local_profile ADD COLUMN settings_dirty INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE local_profile ADD COLUMN settings_owner TEXT NOT NULL DEFAULT ''",
]


_MIGRATION_V15 = list(DATA_TABLES)


_MIGRATION_V16 = list(FILE_TABLES)
_MIGRATION_V17 = list(DERIVED_TABLES)
_MIGRATION_V18 = [
    "ALTER TABLE strategy_signal ADD COLUMN account_slot INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE strategy_signal ADD COLUMN account_name TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE strategy_signal ADD COLUMN fill_price REAL",
    "ALTER TABLE strategy_signal ADD COLUMN amount REAL",
    "ALTER TABLE strategy_signal ADD COLUMN commission REAL",
    "ALTER TABLE strategy_signal ADD COLUMN stamp_duty REAL",
    "ALTER TABLE strategy_signal ADD COLUMN transfer_fee REAL",
    "ALTER TABLE strategy_signal ADD COLUMN total_fee REAL",
    "ALTER TABLE strategy_signal ADD COLUMN fee_source TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE strategy_signal ADD COLUMN fee_profile_json TEXT NOT NULL DEFAULT ''",
]


_MIGRATIONS: dict[int, list[str]] = {
    1: _MIGRATION_V1, 2: _MIGRATION_V2, 3: _MIGRATION_V3, 4: _MIGRATION_V4,
    5: _MIGRATION_V5, 6: _MIGRATION_V6, 7: _MIGRATION_V7, 8: _MIGRATION_V8,
    9: _MIGRATION_V9, 10: _MIGRATION_V10, 11: _MIGRATION_V11, 12: _MIGRATION_V12,
    13: _MIGRATION_V13, 14: _MIGRATION_V14, 15: _MIGRATION_V15,
    16: _MIGRATION_V16,
    17: _MIGRATION_V17,
    18: _MIGRATION_V18,
}
_POST_MIGRATIONS = {12: _post_v12}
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
        target = _LATEST_VERSION
        if db_path.exists() and 0 < current_version < target:
            # 升级前先留一份二进制快照：v11 动了 outbox 的列与业务表补数，
            # 一旦某台机器的库里有超出预期的行（老版本手改过 schema 之类），
            # 没有快照就只能靠备份链恢复。只留一份、按版本命名，不反复复制。
            backup = db_path.with_name(f"{db_path.name}.v{current_version}.bak")
            if not backup.exists():
                import shutil

                conn.close()
                shutil.copy2(db_path, backup)
                conn = sqlite3.connect(str(db_path))
                logger.info("迁移前备份已保存：%s", backup)
        for version in sorted(_MIGRATIONS):
            if current_version >= version:
                continue
            _apply_statements(conn, _MIGRATIONS[version])
            post = _POST_MIGRATIONS.get(version)
            if post is not None:
                # 纯 SQL 表达不了的补数（如 sha256）走 Python，仍在同一版本内提交
                post(conn)
            conn.execute(f"PRAGMA user_version = {version}")
            conn.commit()
            logger.info("迁移 v%s 已应用", version)

        # 合并自愈：两条开发线都占用过 v11，出现过"库标着 v13、内容是本机那套、
        # 唯独缺 strategy_id"的库。编号之外再按列/表存在性补一遍（全部幂等），
        # 补完对齐到最新版本号，避免老编号被误判成"已是最新"。
        _apply_statements(conn, [s for v in range(11, _LATEST_VERSION + 1)
                                 for s in _MIGRATIONS[v]])
        conn.execute(f"PRAGMA user_version = {_LATEST_VERSION}")
        conn.commit()
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def _apply_statements(conn: sqlite3.Connection, statements: list[str]) -> None:
    """逐条执行迁移语句，对"列/表已存在""表还没建"这类情况直接跳过（幂等）。"""
    for stmt in statements:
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
