"""语音隐私与音频不落盘（REQ-AGT-30）。

- 原始音频默认不落盘（``audio_retention: none``），仅保留转写文本与时间戳；
- 开启留存须记录授权人与保留期；
- 用户可删除转写记录，删除留审计。
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

__all__ = ["RETENTION_MODES", "AudioPolicy", "VoicePrivacy"]

RETENTION_MODES = ("none", "opt_in")


@dataclass
class AudioPolicy:
    retention: str = "none"
    authorized_by: str = ""
    retention_days: int = 0


@dataclass
class TranscriptRecord:
    session_id: str
    text: str
    at: float = field(default_factory=time.time)


class VoicePrivacy:
    def __init__(self, policy: AudioPolicy | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.policy = policy or AudioPolicy()
        self.clock = clock
        self._transcripts: dict[str, TranscriptRecord] = {}
        self._delete_audit: list[dict[str, Any]] = []

    def audio_retention_enabled(self) -> bool:
        return (self.policy.retention == "opt_in"
                and bool(self.policy.authorized_by)
                and self.policy.retention_days > 0)

    def store_transcript(self, session_id: str, text: str) -> TranscriptRecord:
        record = TranscriptRecord(session_id=session_id, text=text, at=self.clock())
        self._transcripts[session_id] = record
        return record

    def list_transcripts(self) -> list[TranscriptRecord]:
        return list(self._transcripts.values())

    def delete_transcript(self, session_id: str, requester: str) -> None:
        if session_id not in self._transcripts:
            raise KeyError(f"转写记录不存在：{session_id}")
        del self._transcripts[session_id]
        self._delete_audit.append({"action": "delete_transcript",
                                   "session_id": session_id,
                                   "by": requester, "at": self.clock()})

    def delete_audit(self) -> list[dict[str, Any]]:
        return list(self._delete_audit)
