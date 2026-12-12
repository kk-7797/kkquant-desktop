"""会话请求/结果契约（REQ-AGT-10）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["CommandRequest", "Clarify", "CommandResult", "SessionError"]


@dataclass
class CommandRequest:
    session_id: str
    raw_text: str
    tenant: str = "default"
    user: str = "anonymous"
    channel: str = "text"
    device_id: str | None = None
    transcript_confidence: float | None = None
    idempotency_key: str | None = None
    args: dict[str, Any] | None = None


@dataclass
class Clarify:
    question: str
    missing_fields: list[str] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class CommandResult:
    command_id: str
    status: str
    intent: list[str] = field(default_factory=list)
    confirmation: dict[str, Any] | None = None
    clarify: Clarify | None = None
    reply_text: str = ""
    trace_id: str = ""
    degraded: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "status": self.status,
            "intent": self.intent,
            "confirmation": self.confirmation,
            "clarify": None if self.clarify is None else {
                "question": self.clarify.question,
                "missing_fields": self.clarify.missing_fields,
                "candidates": self.clarify.candidates,
            },
            "reply_text": self.reply_text,
            "trace_id": self.trace_id,
            "degraded": self.degraded,
        }


class SessionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)
