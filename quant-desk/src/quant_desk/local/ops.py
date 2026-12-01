"""运维体检（P8）：容量/库大小、冲突未解决、blocked 积压、已同步历史清理。

设计（7.2 运维要求）把这几件事按月/按周做，但"人工每月打开 SQLite 敲 SQL"等于没做，
所以给一条只读的体检接口 + 一条清理入口：

- ``ops_report``：一次读全（库大小、outbox 分状态计数、最老待补传、未解决冲突、
  近 30 天审计动作），按阈值给出 ``ok / warn / error`` 与中文处置建议；
- ``purge_synced``：复用 ``SyncOutboxStore.purge_synced``，只清已同步历史，
  pending / failed / blocked 一行不动。

本模块不写库（除显式 purge），不给调度器埋定时任务：由界面/运维脚本按周期调用。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .sync_outbox import SyncOutboxStore

# 容量红线：单机库超过这个体积先看是不是 outbox 历史没清（P8 月检项）
DB_SIZE_WARN_MB = 500
DB_SIZE_ERROR_MB = 1024
# 待补传积压超过这个时长基本说明云端长时间不可用或归属错配
PENDING_AGE_WARN_HOURS = 24
SYNCED_ROWS_WARN = 5000
# 数据层历史保留（KKQ-IMP-DATA-001 §8）：探测记录 30 天、质量事件 90 天。
# 这两张表只增不删，长期不清理会让本机库无限膨胀，也拖慢能力矩阵首屏查询。
DATA_PROBE_RETENTION_DAYS = 30
DATA_QUALITY_RETENTION_DAYS = 90

_EXPECTED_AUDIT_ACTIONS = (
    "order_placed",
    "order_cancelled",
    "sync_outbox_unblock",
    "adopt",
)


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _file_size(path: Path) -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(path) + suffix) if suffix else path
        try:
            if candidate.exists():
                total += candidate.stat().st_size
        except OSError:
            continue
    return total


def _count(conn: sqlite3.Connection, sql: str, params: list[Any] | None = None) -> int:
    try:
        row = conn.execute(sql, params or []).fetchone()
        return int(row[0] if row else 0)
    except sqlite3.Error:
        return 0


def _oldest_pending_at(conn: sqlite3.Connection) -> str | None:
    try:
        row = conn.execute(
            "SELECT MIN(created_at) FROM sync_outbox "
            "WHERE synced_at IS NULL AND blocked_reason IS NULL"
        ).fetchone()
        return row[0] if row and row[0] else None
    except sqlite3.Error:
        return None


def _age_hours(stamp: str | None, now: datetime) -> float | None:
    if not stamp:
        return None
    try:
        parsed = datetime.fromisoformat(str(stamp))
    except ValueError:
        return None
    return max(0.0, (now - parsed).total_seconds() / 3600.0)


def db_stats(db_path: Path) -> dict[str, Any]:
    """只读快照：容量、outbox 分状态、冲突、审计动作。"""
    conn = _connect(db_path)
    try:
        pending = _count(conn, "SELECT COUNT(*) FROM sync_outbox WHERE synced_at IS NULL")
        blocked = _count(conn, "SELECT COUNT(*) FROM sync_outbox WHERE blocked_reason IS NOT NULL")
        synced = _count(conn, "SELECT COUNT(*) FROM sync_outbox WHERE synced_at IS NOT NULL")
        failed = _count(
            conn,
            "SELECT COUNT(*) FROM sync_outbox WHERE synced_at IS NULL AND attempts > 0 "
            "AND blocked_reason IS NULL",
        )
        try:
            conflicts_unresolved = _count(
                conn, "SELECT COUNT(*) FROM sync_conflict WHERE resolved_at IS NULL")
            conflicts_total = _count(conn, "SELECT COUNT(*) FROM sync_conflict")
        except sqlite3.Error:
            conflicts_unresolved = conflicts_total = 0
        oldest_pending = _oldest_pending_at(conn)
        cutoff = (datetime.now() - timedelta(days=30)).isoformat(timespec="seconds")
        audit_rows_30d = _count(conn, "SELECT COUNT(*) FROM local_audit WHERE created_at >= ?",
                                [cutoff])
        actions: list[str] = []
        try:
            rows = conn.execute(
                "SELECT action, COUNT(*) FROM local_audit GROUP BY action ORDER BY action"
            ).fetchall()
            actions = [str(row[0]) for row in rows]
        except sqlite3.Error:
            actions = []
        data = _data_history_stats(conn)
    finally:
        conn.close()

    size_bytes = _file_size(db_path)
    return {
        "path": str(db_path),
        "sizeBytes": size_bytes,
        "sizeMb": round(size_bytes / (1024 * 1024), 2),
        "outbox": {
            "pending": pending,
            "blocked": blocked,
            "failed": failed,
            "synced": synced,
        },
        "oldestPendingAt": oldest_pending,
        "conflicts": {
            "unresolved": conflicts_unresolved,
            "total": conflicts_total,
        },
        "audit": {
            "rows30d": audit_rows_30d,
            "actions": actions,
        },
        "data": data,
    }


def _data_history_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    """数据层历史规模 + 超保留期条数（表缺失时全 0，老库也能出体检）。"""
    probe_cutoff = (datetime.now() - timedelta(days=DATA_PROBE_RETENTION_DAYS)) \
        .isoformat(timespec="seconds")
    quality_cutoff = (datetime.now() - timedelta(days=DATA_QUALITY_RETENTION_DAYS)) \
        .isoformat(timespec="seconds")
    probe_total = _count(conn, "SELECT COUNT(*) FROM data_probe_run")
    probe_stale = _count(
        conn,
        "SELECT COUNT(*) FROM data_probe_run "
        "WHERE COALESCE(finished_at, started_at) < ?", [probe_cutoff])
    quality_total = _count(conn, "SELECT COUNT(*) FROM data_quality_event")
    quality_stale = _count(
        conn, "SELECT COUNT(*) FROM data_quality_event WHERE created_at < ?",
        [quality_cutoff])
    return {
        "probeRuns": probe_total,
        "probeRunsStale": probe_stale,
        "probeRetentionDays": DATA_PROBE_RETENTION_DAYS,
        "qualityEvents": quality_total,
        "qualityEventsStale": quality_stale,
        "qualityRetentionDays": DATA_QUALITY_RETENTION_DAYS,
    }


def purge_data_history(db_path: Path, *, probe_days: int = DATA_PROBE_RETENTION_DAYS,
                       quality_days: int = DATA_QUALITY_RETENTION_DAYS) -> dict[str, int]:
    """删除超保留期的探测记录与质量事件，返回删除条数。

    只删时间早于保留线的行：能力矩阵读的是每能力最新一次探测，清历史不影响
    「本机有什么」的结论；质量事件同样只用于追溯，不做累计口径。
    """
    probe_cutoff = (datetime.now() - timedelta(days=max(1, int(probe_days)))) \
        .isoformat(timespec="seconds")
    quality_cutoff = (datetime.now() - timedelta(days=max(1, int(quality_days)))) \
        .isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        probe_deleted = 0
        quality_deleted = 0
        try:
            cur = conn.execute(
                "DELETE FROM data_probe_run WHERE COALESCE(finished_at, started_at) < ?",
                (probe_cutoff,))
            probe_deleted = int(cur.rowcount or 0)
        except sqlite3.Error:
            pass
        try:
            cur = conn.execute(
                "DELETE FROM data_quality_event WHERE created_at < ?", (quality_cutoff,))
            quality_deleted = int(cur.rowcount or 0)
        except sqlite3.Error:
            pass
        conn.commit()
    finally:
        conn.close()
    return {"probeRuns": probe_deleted, "qualityEvents": quality_deleted}


def ops_report(db_path: Path, now: datetime | None = None) -> dict[str, Any]:
    """体检结果：原始计数 + 逐项检查（id / level / title / detail / action）。

    ``level`` 只有 ok / warn / error：界面按颜色渲染，脚本按非 ok 退出码告警。
    """
    now = now or datetime.now()
    stats = db_stats(db_path)
    checks: list[dict[str, str]] = []

    def add(check_id: str, level: str, title: str, detail: str, action: str = "") -> None:
        checks.append({"id": check_id, "level": level, "title": title,
                       "detail": detail, "action": action})

    size_mb = stats["sizeMb"]
    if size_mb >= DB_SIZE_ERROR_MB:
        add("db_size", "error", "本机库体积过大",
            f"{size_mb} MB ≥ {DB_SIZE_ERROR_MB} MB",
            "先清已同步历史（保留 30 天/2000 条），仍大再排查日志与回测快照")
    elif size_mb >= DB_SIZE_WARN_MB:
        add("db_size", "warn", "本机库体积偏大", f"{size_mb} MB ≥ {DB_SIZE_WARN_MB} MB",
            "月检：确认已同步历史已清理")
    else:
        add("db_size", "ok", "本机库体积正常", f"{size_mb} MB")

    blocked = stats["outbox"]["blocked"]
    if blocked:
        add("blocked_outbox", "error", "有被阻塞的补传（不可自愈）",
            f"{blocked} 条 403 归属错配，自动补传已停",
            "周检：切回正确账号后到「账户管理 · 补传状态」解除阻塞")
    else:
        add("blocked_outbox", "ok", "无阻塞补传", "0 条")

    unresolved = stats["conflicts"]["unresolved"]
    if unresolved:
        add("sync_conflict", "warn", "有未裁决的同步冲突",
            f"{unresolved} 条（共 {stats['conflicts']['total']} 条）",
            "周检：在「账户管理 · 同步冲突」逐条裁决")
    else:
        add("sync_conflict", "ok", "无未裁决冲突", "0 条")

    age = _age_hours(stats["oldestPendingAt"], now)
    if age is not None and age >= PENDING_AGE_WARN_HOURS:
        add("pending_age", "warn", "待补传积压时间过长",
            f"最老一条已等 {age:.1f} 小时（阈值 {PENDING_AGE_WARN_HOURS}h）",
            "检查登录态/云端可达；401 不记失败，重新登录后会自动接上")
    else:
        add("pending_age", "ok", "待补传无长时积压",
            "无待补传" if age is None else f"最老 {age:.1f} 小时")

    synced = stats["outbox"]["synced"]
    if synced >= SYNCED_ROWS_WARN:
        add("synced_rows", "warn", "已同步历史偏多",
            f"{synced} 条 ≥ {SYNCED_ROWS_WARN} 条",
            "执行一次清理：保留 30 天且最多 2000 条（pending/failed/blocked 不动）")
    else:
        add("synced_rows", "ok", "已同步历史正常", f"{synced} 条")

    data_stats = stats.get("data") or {}
    stale_total = int(data_stats.get("probeRunsStale") or 0) \
        + int(data_stats.get("qualityEventsStale") or 0)
    if stale_total:
        add("data_history", "warn", "数据层历史超保留期未清理",
            f"探测记录超 {DATA_PROBE_RETENTION_DAYS} 天 "
            f"{data_stats.get('probeRunsStale') or 0} 条，质量事件超 "
            f"{DATA_QUALITY_RETENTION_DAYS} 天 {data_stats.get('qualityEventsStale') or 0} 条",
            "执行一次数据历史清理（探测 30 天 / 质量事件 90 天）")
    else:
        add("data_history", "ok", "数据层历史在保留期内",
            f"探测 {data_stats.get('probeRuns') or 0} 条 / 质量事件 "
            f"{data_stats.get('qualityEvents') or 0} 条")

    present = set(stats["audit"]["actions"])
    missing = [name for name in _EXPECTED_AUDIT_ACTIONS if name not in present]
    # 新库/近 30 天没动过：没有动作是正常的，不当告警；有动作但缺关键项才提示
    audit_warn = bool(missing) and bool(present)
    add("audit_actions", "warn" if audit_warn else "ok", "审计动作覆盖",
        "近 30 天：" + ("、".join(stats["audit"]["actions"]) or "暂无"),
        "未出现：" + "、".join(missing) + "（确认相关流程是否真的跑过）" if audit_warn else "")

    worst = "ok"
    for check in checks:
        if check["level"] == "error":
            worst = "error"
            break
        if check["level"] == "warn" and worst == "ok":
            worst = "warn"

    return {
        "generatedAt": now.isoformat(timespec="seconds"),
        "level": worst,
        "stats": stats,
        "checks": checks,
    }


def purge_synced(db_path: Path, retention_days: int = 30, keep_latest: int = 2000) -> int:
    """清理已同步历史（只动 ``synced_at`` 非空的行），返回删除条数。"""
    store = SyncOutboxStore(db_path)
    return store.purge_synced(retention_days=retention_days, keep_latest=keep_latest)


# --- 一键清空本机全部业务数据（高危不可逆，前端两步复核后调用）------------------

# data_dir 顶层可随本机数据一并删除的业务态 JSON（精确文件名）。
# 只列账本 / 状态 / 配置；内置资源、训练数据集不在此列。
_PURGE_JSON_NAMES = frozenset({
    "accounts.json",
    "monitor_rules.json",
    "risk_state.json",
    "allocation.json",
    "llm_config.json",
    "trade_config.json",
    "confirm.json",
    "receipts.json",
    "trading_holidays.json",
})
# 模拟盘账本按归属分文件：paper_account.json / paper_account_person_<id>.json
_PURGE_JSON_PREFIXES = ("paper_account",)
_DB_NAME = "quant_desk.sqlite3"


def _purge_db_tables(db_path: Path) -> dict[str, int]:
    """清空库内所有业务表数据，返回每张表删除的行数；库不存在返回空。"""
    if not db_path.exists():
        return {}
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        cleared: dict[str, int] = {}
        for (name,) in rows:
            try:
                cur = conn.execute(f'DELETE FROM "{name}"')
                cleared[name] = int(cur.rowcount or 0)
            except sqlite3.Error:
                cleared[name] = 0
        try:
            conn.execute("DELETE FROM sqlite_sequence")
        except sqlite3.Error:
            pass
        conn.commit()
        try:
            conn.execute("VACUUM")
        except sqlite3.Error:
            pass
        return cleared
    finally:
        conn.close()


def _is_purge_file(name: str) -> bool:
    if name == _DB_NAME:
        return False
    if name.endswith(".bak"):
        return True
    if name in (f"{_DB_NAME}-wal", f"{_DB_NAME}-shm"):
        return True
    if name in _PURGE_JSON_NAMES:
        return True
    return any(name.startswith(prefix) for prefix in _PURGE_JSON_PREFIXES)


def purge_all_local_data(data_dir: Path) -> dict[str, Any]:
    """清空本机全部业务数据：sqlite 业务表 + 业务 JSON / 备份文件。

    高危不可逆，仅在前端两步复核后由「清除本地数据」入口调用。口径：
      - 只动 ``data_dir`` 顶层与本机库；不递归删除子目录（行情仓 / 数据集另行评估）；
      - 不碰云端副本：账号侧策略、账本由云端与网页端管理；
      - 库文件被运行时持有时走表 DELETE，不依赖独占删文件；JSON / 备份尽力删除；
      - 返回 ``restartRequired=True``：后端内存态（账本 / 规则等）需重启引擎才彻底复位。
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    tables = _purge_db_tables(data_dir / _DB_NAME)

    deleted_files: list[str] = []
    for entry in data_dir.iterdir():
        if not entry.is_file() or not _is_purge_file(entry.name):
            continue
        try:
            entry.unlink()
            deleted_files.append(entry.name)
        except OSError:
            # 文件被占用等情况留给重启后清理，不阻断其余删除
            continue

    return {
        "tables": tables,
        "deletedFiles": sorted(deleted_files),
        "restartRequired": True,
    }
