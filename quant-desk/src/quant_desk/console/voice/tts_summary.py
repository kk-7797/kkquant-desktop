"""语音输出摘要与明细回落（REQ-AGT-27）。

播报仅结论性摘要（≤30s）；明细/表格/多条建议回落文本卡片并提示"已发到屏幕/应用"；
一次返回 5 条建议只播报条数与最关键 1 条；播报内容不含凭证与完整账户号。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["MAX_SPEAK_SECS", "SpeechSummary", "TtsSummarizer"]

MAX_SPEAK_SECS = 30
_MAX_CHARS = 120
_LONG_DIGITS_RE = re.compile(r"\b\d{8,}\b")
_BEARER_RE = re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+")


@dataclass
class SpeechSummary:
    speak_text: str
    detail_ref: str | None = None
    fallback_to_text: bool = False


class TtsSummarizer:
    @staticmethod
    def _mask(text: str) -> str:
        text = _BEARER_RE.sub("Bearer ***", text)
        return _LONG_DIGITS_RE.sub("***", text)

    def summarize(self, reply_text: str, *, detail_present: bool = False,
                  recommendations_count: int = 0) -> SpeechSummary:
        clean = self._mask(reply_text or "")
        detail_ref: str | None = None

        if recommendations_count > 1:
            first_line = clean.splitlines()[0] if clean else ""
            speak = f"共 {recommendations_count} 条建议，最关键：{first_line[:_MAX_CHARS]}"
            detail_ref = "明细已发到屏幕/应用"
        elif detail_present or len(clean) > 200:
            speak = clean[:_MAX_CHARS] + "…"
            detail_ref = "明细已发到屏幕/应用"
        else:
            speak = clean

        if not speak:
            speak = "已完成。"
        return SpeechSummary(speak_text=speak, detail_ref=detail_ref,
                             fallback_to_text=detail_ref is not None)
