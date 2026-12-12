"""ASR/TTS 厂商适配（REQ-AGT-26）：以注入的传输函数对接具体平台，默认不联网。"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

__all__ = ["HttpAsrGateway", "HttpTtsGateway"]

PostAudio = Callable[[bytes], Awaitable[dict[str, Any]]]
PostText = Callable[[str], Awaitable[bytes]]


class HttpAsrGateway:
    def __init__(self, post_audio: PostAudio) -> None:
        self.post_audio = post_audio

    async def transcribe(self, audio: bytes) -> tuple[str, float]:
        data = await self.post_audio(audio)
        return str(data.get("text") or ""), float(data.get("confidence") or 0.0)


class HttpTtsGateway:
    def __init__(self, post_text: PostText) -> None:
        self.post_text = post_text

    async def synthesize(self, text: str) -> bytes:
        return await self.post_text(text)
