"""语音输入/输出契约（REQ-AGT-25）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["VOICE_CHANNEL", "VoiceTranscript", "VoiceReply"]

VOICE_CHANNEL = "voice"


@dataclass
class VoiceTranscript:
    session_id: str
    device_id: str
    user: str
    tenant: str
    text: str
    confidence: float = 1.0
    audio_retention: str = "none"      # 默认不落盘

    @property
    def channel(self) -> str:
        return VOICE_CHANNEL


@dataclass
class VoiceReply:
    speak_text: str
    detail_ref: str | None = None
    needs_retell: bool = False
    retell_question: str = ""
    status: str = "ok"
    trace_id: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "speak_text": self.speak_text,
            "detail_ref": self.detail_ref,
            "needs_retell": self.needs_retell,
            "retell_question": self.retell_question,
            "status": self.status,
            "trace_id": self.trace_id,
            "meta": self.meta,
        }
