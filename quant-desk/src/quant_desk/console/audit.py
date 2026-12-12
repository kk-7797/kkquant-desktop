"""审计 13 要素骨架与调用前落库（fail-closed）+ 拒绝/回滚检索（REQ-AGT-35、47、37）。

- 审计与运行日志分离（本地 SQLite，预留转发 kk-audit）。
- 写操作**调用上游前**必须同步落 ``phase=pre`` 记录；落库失败即抛
  ``AuditUnavailable``，写操作随之中止（fail-closed）。
- 支持按 ``deny / injection / confirm_expired / compensation_failed`` 检索。
"""
from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

__all__ = [
    "AUDIT_ELEMENTS",
    "AuditUnavailable",
    "AuditRecord",
    "AuditRecorder",
]

# 需求列举的审计要素（tenant/user 合并计为 1 组，故称 13 要素）。
AUDIT_ELEMENTS: tuple[str, ...] = (
    "session_id", "tenant", "user", "channel", "raw_text_masked", "intent",
    "capability_id", "risk_level", "args_masked", "confirmation_id", "result",
    "upstream_business_code", "duration_ms", "trace_id",
)


class AuditUnavailable(RuntimeError):
    """审计落库失败；写操作应据此中止。"""


@dataclass
class AuditRecord:
    session_id: str
    tenant: str = "default"
    user: str = "anonymous"
    channel: str = "text"
    raw_text_masked: str = ""
    intent: str = ""
    capability_id: str = ""
    risk_level: str = ""
    args_masked: str = ""              # 已脱敏后的 JSON 字符串
    confirmation_id: str = ""
    result: str = ""
    upstream_business_code: str = ""
    duration_ms: int = 0
    trace_id: str = ""
    span_id: str = ""
    phase: str = "post"                # pre | post
    event_type: str = "normal"         # normal | deny | injection | confirm_expired | compensation_failed
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_row(self) -> tuple[Any, ...]:
        return (
            self.session_id, self.tenant, self.user, self.channel,
            self.raw_text_masked, self.intent, self.capability_id, self.risk_level,
            self.args_masked, self.confirmation_id, self.result,
            self.upstream_business_code, self.duration_ms, self.trace_id,
            self.span_id, self.phase, self.event_type, self.created_at,
        )


_COLUMNS = (
    "session_id, tenant, user, channel, raw_text_masked, intent, capability_id, "
    "risk_level, args_masked, confirmation_id, result, upstream_business_code, "
    "duration_ms, trace_id, span_id, phase, event_type, created_at"
)


class AuditRecorder:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS audit_records ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "session_id TEXT, tenant TEXT, user TEXT, channel TEXT, "
                    "raw_text_masked TEXT, intent TEXT, capability_id TEXT, risk_level TEXT, "
                    "args_masked TEXT, confirmation_id TEXT, result TEXT, "
                    "upstream_business_code TEXT, duration_ms INTEGER, trace_id TEXT, "
                    "span_id TEXT, phase TEXT, event_type TEXT, created_at TEXT)"
                )
                conn.commit()
            finally:
                conn.close()

    def record(self, record: AuditRecord) -> None:
        """追加一条审计；失败抛 ``AuditUnavailable``。"""
        try:
            with self._lock:
                conn = self._connect()
                try:
                    conn.execute(
                        f"INSERT INTO audit_records ({_COLUMNS}) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        record.to_row(),
                    )
                    conn.commit()
                finally:
                    conn.close()
        except sqlite3.Error as exc:  # noqa: BLE001 - 统一转审计不可用
            raise AuditUnavailable(f"审计落库失败：{exc}") from exc

    def record_pre(self, record: AuditRecord) -> None:
        record.phase = "pre"
        self.record(record)

    def record_post(self, record: AuditRecord) -> None:
        record.phase = "post"
        self.record(record)

    def search(self, event_type: str | None = None, trace_id: str | None = None,
               limit: int = 100) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if event_type:
            clauses.append("event_type = ?")
            params.append(event_type)
        if trace_id:
            clauses.append("trace_id = ?")
            params.append(trace_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM audit_records{where} ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(sql, params).fetchall()
            finally:
                conn.close()
        return [dict(row) for row in rows]

    @staticmethod
    def dumps_args(args: dict[str, Any] | None) -> str:
        return json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
