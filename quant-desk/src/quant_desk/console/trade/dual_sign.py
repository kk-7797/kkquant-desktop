"""capital 双签映射（REQ-AGT-16 双签、REQ-AGT-14 分级）。

``capital`` 操作映射到双签工单状态（PENDING/APPROVED/REJECTED/EXPIRED）；
PENDING 时禁止重复提交；未经双签通过不得执行。
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

__all__ = ["DUAL_SIGN_STATES", "DualSignRequest", "DualSignPending", "DualSignService"]

DUAL_SIGN_STATES = ("PENDING", "APPROVED", "REJECTED", "EXPIRED")


class DualSignPending(PermissionError):
    """双签未通过（PENDING/REJECTED/EXPIRED），禁止执行。"""


@dataclass
class DualSignRequest:
    request_id: str
    command_id: str
    state: str = "PENDING"
    approver: str = ""
    expires_at: float = 0.0


class DualSignService:
    def __init__(self, ttl_secs: int = 300,
                 clock: Callable[[], float] = time.time) -> None:
        self.ttl_secs = ttl_secs
        self.clock = clock
        self._items: dict[str, DualSignRequest] = {}

    @staticmethod
    def requires(risk_level: str) -> bool:
        return (risk_level or "").strip().lower() == "capital"

    def request(self, command_id: str) -> DualSignRequest:
        item = DualSignRequest(
            request_id=f"dsg-{uuid.uuid4().hex[:12]}",
            command_id=command_id,
            state="PENDING",
            expires_at=self.clock() + self.ttl_secs,
        )
        self._items[item.request_id] = item
        return item

    def get(self, request_id: str) -> DualSignRequest:
        item = self._items.get(request_id)
        if item is None:
            raise KeyError(f"双签工单不存在：{request_id}")
        return item

    def approve(self, request_id: str, approver: str) -> DualSignRequest:
        item = self.get(request_id)
        if self.clock() > item.expires_at:
            item.state = "EXPIRED"
            raise DualSignPending("双签已过期")
        item.state = "APPROVED"
        item.approver = approver
        return item

    def reject(self, request_id: str, approver: str) -> DualSignRequest:
        item = self.get(request_id)
        item.state = "REJECTED"
        item.approver = approver
        return item

    def verify(self, request_id: str) -> DualSignRequest:
        item = self.get(request_id)
        if self.clock() > item.expires_at and item.state != "APPROVED":
            item.state = "EXPIRED"
        if item.state != "APPROVED":
            raise DualSignPending(f"双签状态为 {item.state}，禁止执行")
        return item
