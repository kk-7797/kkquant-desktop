"""语音网关抽象层（REQ-AGT-26）：ASR 转写 / TTS 播报与具体厂商解耦。"""
from __future__ import annotations

from collections.abc import Awaitable
from typing import Protocol

__all__ = ["AsrGateway", "TtsGateway", "VoiceUnavailable", "VoiceGateway"]


class VoiceUnavailable(RuntimeError):
    """ASR/TTS 不可用，应回落到文本。"""


class AsrGateway(Protocol):
    def transcribe(self, audio: bytes) -> Awaitable[tuple[str, float]]: ...


class TtsGateway(Protocol):
    def synthesize(self, text: str) -> Awaitable[bytes]: ...


class VoiceGateway:
    def __init__(self, asr: AsrGateway | None = None,
                 tts: TtsGateway | None = None) -> None:
        self.asr = asr
        self.tts = tts

    async def transcribe(self, audio: bytes) -> tuple[str, float]:
        if self.asr is None:
            raise VoiceUnavailable("ASR 网关未配置")
        return await self.asr.transcribe(audio)

    async def speak(self, text: str) -> bytes:
        if self.tts is None:
            raise VoiceUnavailable("TTS 网关未配置")
        return await self.tts.synthesize(text)
