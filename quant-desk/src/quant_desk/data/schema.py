"""数据能力层的建表语句（schema v15 基础 + v16 文件导入 + v17 派生）。

单独成模块的原因：迁移（``local/migration.py``）与运行时仓储（``data/registry.py``）
都要用同一份 DDL。放在任一侧互相 import 都会把 httpx / fastapi 之类的运行时依赖
拖进迁移链，所以这里只留纯 SQL，零依赖。

P0 只写入 ``data_capability`` / ``data_probe_run``；其余表（``bar_daily`` 等）
按实施计划 KKQ-IMP-DATA-001 一并建好，避免 P1–P3 每加一张表就升一次版本号。
P2b 的文件导入与 P3a 的派生结果各占一次版本（v16 / v17），DDL 同样放在这里。
"""
from __future__ import annotations

__all__ = ["DATA_TABLES", "FILE_TABLES", "DERIVED_TABLES", "RESEARCH_TABLES",
           "CALENDAR_TABLES", "ensure_data_tables"]

DATA_TABLES: tuple[str, ...] = (
    # 能力矩阵：每能力 × 每 Provider 一行
    """
    CREATE TABLE IF NOT EXISTS data_capability (
        capability_id TEXT NOT NULL,
        provider_id   TEXT NOT NULL,
        contract_ver  INTEGER NOT NULL DEFAULT 1,
        status        TEXT NOT NULL,
        coverage_json TEXT,
        latency_ms    INTEGER,
        last_ok_at    TEXT,
        last_probe_at TEXT NOT NULL,
        error_class   TEXT,
        error_msg     TEXT,
        ttl_secs      INTEGER NOT NULL DEFAULT 600,
        PRIMARY KEY (capability_id, provider_id)
    )
    """,
    # 探测批次：一次手动/预热探测的汇总
    """
    CREATE TABLE IF NOT EXISTS data_probe_run (
        id          TEXT PRIMARY KEY,
        started_at  TEXT NOT NULL,
        finished_at TEXT,
        provider_id TEXT NOT NULL,
        total       INTEGER NOT NULL DEFAULT 0,
        ok          INTEGER NOT NULL DEFAULT 0,
        failed      INTEGER NOT NULL DEFAULT 0,
        detail_json TEXT
    )
    """,
    # 数据质量事件：降级 / 多源不一致 / 缺口 / 派生 / 未来函数
    """
    CREATE TABLE IF NOT EXISTS data_quality_event (
        id            TEXT PRIMARY KEY,
        capability_id TEXT NOT NULL,
        source        TEXT NOT NULL,
        symbol        TEXT,
        as_of         TEXT,
        kind          TEXT NOT NULL,
        detail_json   TEXT,
        created_at    TEXT NOT NULL
    )
    """,
    # 日线仓：adjust 进主键，复权口径不允许混存
    """
    CREATE TABLE IF NOT EXISTS bar_daily (
        symbol      TEXT NOT NULL,
        date        TEXT NOT NULL,
        adjust      TEXT NOT NULL DEFAULT 'none',
        open        REAL, high REAL, low REAL, close REAL,
        volume      REAL, amount REAL,
        source      TEXT NOT NULL,
        ingested_at TEXT NOT NULL,
        PRIMARY KEY (symbol, date, adjust)
    )
    """,
    # 复权因子
    """
    CREATE TABLE IF NOT EXISTS adj_factor (
        symbol TEXT NOT NULL,
        date   TEXT NOT NULL,
        factor REAL NOT NULL,
        source TEXT NOT NULL,
        PRIMARY KEY (symbol, date)
    )
    """,
    # 区间缺口：不许用相邻日填充
    """
    CREATE TABLE IF NOT EXISTS data_gap (
        symbol     TEXT NOT NULL,
        capability TEXT NOT NULL,
        start_date TEXT NOT NULL,
        end_date   TEXT NOT NULL,
        reason     TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    # 策略声明的数据需求（随版本，不覆盖历史）
    """
    CREATE TABLE IF NOT EXISTS strategy_data_req (
        strategy_id   TEXT NOT NULL,
        version       INTEGER NOT NULL,
        manifest_json TEXT NOT NULL,
        checked_at    TEXT,
        check_result  TEXT,
        PRIMARY KEY (strategy_id, version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_data_quality_created"
    " ON data_quality_event (created_at)",
    "CREATE INDEX IF NOT EXISTS idx_data_probe_finished"
    " ON data_probe_run (provider_id, finished_at)",
)

# v16：文件导入（P2b）。原始文件按数据集登记，解析后的行进 data_record，
# 保留 payload_json 而不是拆列——财务/板块列会变，硬拆列会让老文件导不进来。
FILE_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS data_file_dataset (
        id            TEXT PRIMARY KEY,
        capability_id TEXT NOT NULL,
        name          TEXT NOT NULL,
        source_path   TEXT NOT NULL,
        stored_path   TEXT NOT NULL,
        format        TEXT NOT NULL,
        columns_json  TEXT,
        mapping_json  TEXT,
        row_count     INTEGER NOT NULL DEFAULT 0,
        symbol_count  INTEGER NOT NULL DEFAULT 0,
        start_date    TEXT,
        end_date      TEXT,
        status        TEXT NOT NULL,
        error         TEXT,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS data_record (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        capability_id TEXT NOT NULL,
        dataset_id    TEXT NOT NULL,
        symbol        TEXT,
        as_of         TEXT,
        payload_json  TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_file_dataset_capability"
    " ON data_file_dataset (capability_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_data_record_lookup"
    " ON data_record (capability_id, symbol, as_of)",
    "CREATE INDEX IF NOT EXISTS idx_data_record_dataset"
    " ON data_record (dataset_id)",
)


# v17：派生结果（P3）。画像/涨跌停池/复权因子都按规则版本存，
# 规则升级后旧结果不覆盖，回测可以指定 rule_version 复现。
DERIVED_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS data_derived (
        capability_id TEXT NOT NULL,
        symbol        TEXT NOT NULL,
        as_of         TEXT NOT NULL,
        rule_version  TEXT NOT NULL,
        source        TEXT NOT NULL DEFAULT 'derived',
        payload_json  TEXT NOT NULL,
        created_at    TEXT NOT NULL,
        PRIMARY KEY (capability_id, symbol, as_of, rule_version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_derived_capability_date"
    " ON data_derived (capability_id, as_of)",
)


# v18：公共研究源落库（P4）。财务/预期/公告/估值四类共用一张表：
# 它们的形状差异都在 payload_json 里，拆四张表只会让「最近一次成功是什么时候」
# 这类查询写四遍。主键按 (能力, 标的, 时点) 幂等覆盖，重抓不会写重复行。
RESEARCH_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS research_record (
        capability_id TEXT NOT NULL,
        symbol        TEXT NOT NULL,
        as_of         TEXT NOT NULL,
        payload_json  TEXT NOT NULL,
        source        TEXT NOT NULL,
        fetched_at    TEXT NOT NULL,
        PRIMARY KEY (capability_id, symbol, as_of)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_research_lookup"
    " ON research_record (capability_id, symbol, as_of)",
)


# v19：交易日历快照。网关有 ``/v1/market/calendar/trading-days``，但只在在线时可用；
# 区间缺口判定、跨休市涨跌、回测对齐都需要「哪天应该开市」的本地参照，所以把取到的
# 日期落一张表。按 (日期, 市场) 幂等覆盖：同一天被不同来源写过，以最后一次为准，
# 并在行上留 source，界面能看出这份日历是从哪来的。
CALENDAR_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS trading_calendar (
        day        TEXT NOT NULL,
        market     TEXT NOT NULL DEFAULT 'CN',
        source     TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (day, market)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_calendar_market_day"
    " ON trading_calendar (market, day)",
)


def ensure_data_tables(conn) -> None:
    """幂等建表：供不跑迁移的单元测试/轻量脚本使用。"""
    for stmt in (*DATA_TABLES, *FILE_TABLES, *DERIVED_TABLES, *RESEARCH_TABLES,
                 *CALENDAR_TABLES):
        conn.execute(stmt)
    conn.commit()
