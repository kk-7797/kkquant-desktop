"""指令级幂等（REQ-AGT-13）。

由"会话标识 + 意图摘要 + 关键参数"稳定生成幂等键；语音重发 / 网络重试 / 重复点击
复用同一键。写调用超时/断连标记 ``timeout_unknown``，必须按原键查询对账，
禁止盲目换新键重发。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

__all__ = ["IdempotencyRecord", "IdempotencyManager"]


def _canonical(args: dict[str, Any]) -> str:
    return json.dumps(args or {}, sort_keys=True, ensure_ascii=False, default=str)


@dataclass
class IdempotencyRecord:
    key: str
    status: str = "started"        # started | timeout_unknown | done
    result: Any = None
    attempts: int = 1
    history: list[str] = field(default_factory=list)


class IdempotencyManager:
    def __init__(self) -> None:
        self._records: dict[str, IdempotencyRecord] = {}

    @staticmethod
    def key_for(session_id: str, intent: str, args: dict[str, Any]) -> str:
        material = json.dumps(
            {"session": session_id, "intent": intent, "args": _canonical(args)},
            sort_keys=True, ensure_ascii=False,
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]

    def begin(self, key: str) -> Any:
        """登记一次尝试；若此前已完成，直接返回首次结果（不重复执行）。"""
        record = self._records.get(key)
        if record is None:
            self._records[key] = IdempotencyRecord(key=key)
            return None
        record.attempts += 1
        record.history.append(record.status)
        if record.status == "done":
            return record.result
        return None

    def mark_timeout_unknown(self, key: str) -> None:
        record = self._records.setdefault(key, IdempotencyRecord(key=key))
        record.status = "timeout_unknown"

    def mark_done(self, key: str, result: Any) -> None:
        record = self._records.setdefault(key, IdempotencyRecord(key=key))
        record.status = "done"
        record.result = result

    def status(self, key: str) -> str | None:
        record = self._records.get(key)
        return record.status if record else None

    def requires_reconcile(self, key: str) -> bool:
        """超时不可知的键必须先按原键查询对账，不得直接换新键重发。"""
        return self.status(key) == "timeout_unknown"
