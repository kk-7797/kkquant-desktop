"""M5 语音接入测试（T-AGT-037～043，REQ-AGT-25～30）。"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.console.auth import Identity
from quant_desk.console.session_models import CommandResult
from quant_desk.console.voice.device_binding import (
    DeviceBindingService,
    DeviceNotBound,
)
from quant_desk.console.voice.models import VoiceTranscript
from quant_desk.console.voice.privacy import AudioPolicy, VoicePrivacy
from quant_desk.console.voice.retell import RetellService
from quant_desk.console.voice.service import VoiceService
from quant_desk.console.voice.session_window import (
    MAX_WINDOW_SECS,
    SessionExpired,
    SessionWindow,
)
from quant_desk.console.voice.tts_summary import TtsSummarizer


class FakeCommandService:
    def __init__(self) -> None:
        self.requests: list[Any] = []

    async def handle(self, request: Any, identity: Identity) -> CommandResult:
        self.requests.append(request)
        return CommandResult(command_id="c1", status="ok", intent=["market_quote"],
                             reply_text="行情：600519 最新价 12.30", trace_id="t1")


def _identity() -> Identity:
    return Identity(tenant="t1", user="alice", scopes=frozenset({"read", "capital"}))


# ---------------------------------------------------------------------------
# 会话窗口
# ---------------------------------------------------------------------------
def test_session_window_default_and_cap():
    now = [1000.0]
    window = SessionWindow(clock=lambda: now[0])
    session = window.open("dev1", "alice", "t1")
    assert session.expire_at - session.wake_at == 60
    capped = window.open("dev1", "alice", "t1", window_secs=999)
    assert capped.expire_at - capped.wake_at == MAX_WINDOW_SECS

    now[0] += 61
    with pytest.raises(SessionExpired):
        window.require_active(session)


def test_session_requires_all_four_elements():
    window = SessionWindow()
    session = window.open("dev1", "", "t1")  # 缺 user
    assert window.is_active(session) is False


# ---------------------------------------------------------------------------
# 设备绑定
# ---------------------------------------------------------------------------
def test_device_binding_and_forbidden_direct_routes():
    service = DeviceBindingService()
    with pytest.raises(DeviceNotBound):
        service.require_bound("dev1")

    service.bind("dev1", "alice", "t1")
    assert service.require_bound("dev1").state == "bound"
    service.unbind("dev1", by="alice")
    with pytest.raises(DeviceNotBound):
        service.require_bound("dev1")
    assert service.get("dev1").audit[-1]["action"] == "unbind"

    with pytest.raises(DeviceNotBound):
        service.assert_not_direct("/v1/orders")


# ---------------------------------------------------------------------------
# 敏感要素复述
# ---------------------------------------------------------------------------
def test_retell_lists_sensitive_elements():
    transcript = VoiceTranscript("s1", "dev1", "alice", "t1",
                                 "买入 600519 100 股 5000 元")
    result = RetellService().check(transcript)
    assert result.needs_retell is True
    assert any("证券代码 600519" in s for s in result.sensitive)
    assert any("数量 100 股" in s for s in result.sensitive)
    assert any("金额 5000 元" in s for s in result.sensitive)


def test_retell_homophone_and_low_confidence():
    homophone = VoiceTranscript("s1", "dev1", "alice", "t1", "买入六零零五幺九一百股")
    assert RetellService().check(homophone).needs_retell is True

    low = VoiceTranscript("s1", "dev1", "alice", "t1", "查看行情", confidence=0.3)
    assert RetellService().check(low).needs_retell is True

    plain = VoiceTranscript("s1", "dev1", "alice", "t1", "你好")
    assert RetellService().check(plain).needs_retell is False


# ---------------------------------------------------------------------------
# 摘要播报与明细回落
# ---------------------------------------------------------------------------
def test_tts_summary_falls_back_for_detail_and_multi_items():
    summarizer = TtsSummarizer()
    long_reply = "第一行\n第二行" + "详情" * 200
    summary = summarizer.summarize(long_reply, detail_present=True)
    assert summary.detail_ref == "明细已发到屏幕/应用"
    assert len(summary.speak_text) <= 200

    multi = summarizer.summarize("建议1；建议2；建议3", recommendations_count=5)
    assert "共 5 条建议" in multi.speak_text
    assert multi.detail_ref is not None


def test_tts_summary_masks_account_and_tokens():
    summarizer = TtsSummarizer()
    speak = summarizer.summarize("账户 8888888888 token Bearer abc.def").speak_text
    assert "8888888888" not in speak
    assert "abc.def" not in speak


# ---------------------------------------------------------------------------
# 隐私与音频不落盘
# ---------------------------------------------------------------------------
def test_privacy_default_no_audio_and_transcript_delete_audit():
    privacy = VoicePrivacy()
    assert privacy.audio_retention_enabled() is False

    privacy.store_transcript("s1", "买入 600519")
    assert len(privacy.list_transcripts()) == 1
    privacy.delete_transcript("s1", requester="alice")
    assert privacy.list_transcripts() == []
    assert privacy.delete_audit()[-1]["action"] == "delete_transcript"


def test_privacy_opt_in_requires_authorizer_and_days():
    assert VoicePrivacy(AudioPolicy("opt_in")).audio_retention_enabled() is False
    assert VoicePrivacy(AudioPolicy("opt_in", "alice", 7)).audio_retention_enabled() is True


# ---------------------------------------------------------------------------
# 语音服务：同权 / 绑定 / 窗口 / 复述不触发命令
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_voice_goes_through_same_command_service():
    binding = DeviceBindingService()
    binding.bind("dev1", "alice", "t1")
    window = SessionWindow()
    session = window.open("dev1", "alice", "t1")
    fake = FakeCommandService()
    service = VoiceService(binding, window, RetellService(), fake)

    reply = await service.handle(
        VoiceTranscript("s1", "dev1", "alice", "t1", "查看行情"), session, _identity())
    assert reply.status == "ok"
    assert fake.requests[0].channel == "voice"


@pytest.mark.asyncio
async def test_voice_unbound_or_expired_rejected():
    window = SessionWindow()
    fake = FakeCommandService()
    service = VoiceService(DeviceBindingService(), window, RetellService(), fake)

    session = window.open("dev1", "alice", "t1")
    with pytest.raises(DeviceNotBound):
        await service.handle(
            VoiceTranscript("s1", "dev1", "alice", "t1", "查看行情"), session, _identity())

    binding = DeviceBindingService()
    binding.bind("dev1", "alice", "t1")
    now = [1000.0]
    window2 = SessionWindow(clock=lambda: now[0])
    expired = window2.open("dev1", "alice", "t1")
    now[0] += 100
    service2 = VoiceService(binding, window2, RetellService(), fake)
    with pytest.raises(SessionExpired):
        await service2.handle(
            VoiceTranscript("s1", "dev1", "alice", "t1", "查看行情"), expired, _identity())


@pytest.mark.asyncio
async def test_voice_sensitive_requires_retell_and_skips_command():
    binding = DeviceBindingService()
    binding.bind("dev1", "alice", "t1")
    window = SessionWindow()
    session = window.open("dev1", "alice", "t1")
    fake = FakeCommandService()
    service = VoiceService(binding, window, RetellService(), fake)

    reply = await service.handle(
        VoiceTranscript("s1", "dev1", "alice", "t1", "买入 600519 100 股"),
        session, _identity())
    assert reply.needs_retell is True
    assert fake.requests == []
