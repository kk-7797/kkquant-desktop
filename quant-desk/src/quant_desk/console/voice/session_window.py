"""语音会话窗口（REQ-AGT-28）：唤醒→窗口内连续对话→超时关闭。

窗口缺省 60s、上限 300s；窗口外不拾音不执行；四要素（session/device/user/tenant）
缺一不得执行写操作。
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

__all__ = ["DEFAULT_WINDOW_SECS", "MAX_WINDOW_SECS", "SessionExpired",
           "VoiceSession", "SessionWindow"]

DEFAULT_WINDOW_SECS = 60
MAX_WINDOW_SECS = 300


class SessionExpired(PermissionError):
    """语音会话窗口已关闭/超时。"""


@dataclass
class VoiceSession:
    session_id: str
    device_id: str
    user: str
    tenant: str
    wake_at: float
    expire_at: float
    active: bool = True


class SessionWindow:
    def __init__(self, default_secs: int = DEFAULT_WINDOW_SECS,
                 max_secs: int = MAX_WINDOW_SECS,
                 clock: Callable[[], float] = time.time) -> None:
        self.default_secs = default_secs
        self.max_secs = max_secs
        self.clock = clock

    def open(self, device_id: str, user: str, tenant: str,
             window_secs: int | None = None) -> VoiceSession:
        secs = self.default_secs if window_secs is None else min(window_secs, self.max_secs)
        now = self.clock()
        return VoiceSession(
            session_id=f"vs-{uuid.uuid4().hex[:12]}",
            device_id=device_id, user=user, tenant=tenant,
            wake_at=now, expire_at=now + secs,
        )

    def is_active(self, session: VoiceSession) -> bool:
        if not session.active or self.clock() > session.expire_at:
            return False
        return bool(session.session_id and session.device_id
                    and session.user and session.tenant)

    def require_active(self, session: VoiceSession) -> VoiceSession:
        if not self.is_active(session):
            raise SessionExpired("语音会话已超时，请重新唤醒")
        return session

    def close(self, session: VoiceSession) -> None:
        session.active = False
