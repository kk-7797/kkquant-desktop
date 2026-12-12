"""全链路 trace 贯通与回放（REQ-AGT-36）。

一次会话共享同一 ``trace_id``，每个工具调用分配 ``span_id``；可按 ``trace_id``
回放"模型看到哪些工具 / 用了什么参数 / 上游返回了什么（脱敏摘要）"。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

__all__ = ["TraceSpan", "TraceRecorder"]


@dataclass
class TraceSpan:
    trace_id: str
    span_id: str
    name: str
    args: dict[str, Any] = field(default_factory=dict)
    result: str = ""
    ok: bool = True
    duration_ms: int = 0


class TraceRecorder:
    """内存轨迹记录器；可按 trace_id 完整回放。"""

    def __init__(self) -> None:
        self._spans: dict[str, list[TraceSpan]] = {}

    @staticmethod
    def new_trace_id() -> str:
        return f"trace-{uuid.uuid4().hex}"

    @staticmethod
    def new_span_id() -> str:
        return f"span-{uuid.uuid4().hex[:12]}"

    def record(self, span: TraceSpan) -> None:
        self._spans.setdefault(span.trace_id, []).append(span)

    def replay(self, trace_id: str) -> list[dict[str, Any]]:
        spans = self._spans.get(trace_id, [])
        # 无 span 时返回空列表，调用方可判定为"孤立调用"并告警。
        return [
            {
                "trace_id": s.trace_id,
                "span_id": s.span_id,
                "name": s.name,
                "args": s.args,
                "result": s.result,
                "ok": s.ok,
                "duration_ms": s.duration_ms,
            }
            for s in spans
        ]
