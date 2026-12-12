"""语音服务编排（REQ-AGT-25～30）。

语音与文本进入同一权限/确认模型（``CommandService``），语音不得绕过确认；
设备须已绑定、会话窗口须有效；敏感要素先复述，低置信不进入确认单；
输出经摘要器播报，明细回落文本。
"""
from __future__ import annotations

from ..auth import Identity
from ..session_models import CommandRequest
from ..session_service import CommandService
from .device_binding import DeviceBindingService
from .models import VoiceReply, VoiceTranscript
from .privacy import VoicePrivacy
from .retell import RetellService
from .session_window import SessionExpired, SessionWindow, VoiceSession
from .tts_summary import TtsSummarizer

__all__ = ["VoiceService"]


class VoiceService:
    def __init__(self, device_binding: DeviceBindingService,
                 session_window: SessionWindow,
                 retell: RetellService,
                 command_service: CommandService,
                 summarizer: TtsSummarizer | None = None,
                 privacy: VoicePrivacy | None = None) -> None:
        self.device_binding = device_binding
        self.session_window = session_window
        self.retell = retell
        self.command_service = command_service
        self.summarizer = summarizer or TtsSummarizer()
        self.privacy = privacy

    async def handle(self, transcript: VoiceTranscript, session: VoiceSession,
                     identity: Identity) -> VoiceReply:
        self.device_binding.require_bound(transcript.device_id)
        self.session_window.require_active(session)
        if session.device_id != transcript.device_id:
            raise SessionExpired("设备与会话不匹配，请重新唤醒")

        if self.privacy is not None:
            self.privacy.store_transcript(session.session_id, transcript.text)

        retell = self.retell.check(transcript)
        if retell.needs_retell:
            # 不进入确认单、不触发任何写操作。
            return VoiceReply(speak_text=retell.question, needs_retell=True,
                              retell_question=retell.question, status="needs_retell")

        request = CommandRequest(
            session_id=session.session_id,
            raw_text=transcript.text,
            tenant=transcript.tenant,
            user=transcript.user,
            channel="voice",
            device_id=transcript.device_id,
            transcript_confidence=transcript.confidence,
        )
        result = await self.command_service.handle(request, identity)
        summary = self.summarizer.summarize(
            result.reply_text, detail_present=len(result.intent) > 1)
        return VoiceReply(
            speak_text=summary.speak_text,
            detail_ref=summary.detail_ref,
            status=result.status,
            trace_id=result.trace_id,
            meta={"fallback_to_text": summary.fallback_to_text},
        )
