"""确认单服务（REQ-AGT-14）。

- ``read`` 免确认；``reversible_write`` 单次确认；``irreversible_write`` 确认+不可回滚警示；
  ``capital`` 确认+双签（双签在 M3 接入）。
- 确认单由确定性代码基于最终校验后入参生成，模型不可改写；有效期缺省 300s、上限 900s；
  确认后修改任意参数需重新确认。
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable

from ...catalog.risk import required_confirmation
from .models import ChangeItem, Confirmation

__all__ = [
    "ConfirmationService",
    "ConfirmError",
    "ConfirmExpired",
    "ConfirmNotPending",
    "ConfirmParamChanged",
]


class ConfirmError(Exception):
    """确认单相关错误基类。"""


class ConfirmExpired(ConfirmError):
    pass


class ConfirmParamChanged(ConfirmError):
    pass


class ConfirmNotPending(ConfirmError):
    pass


class ConfirmationService:
    def __init__(self, ttl_secs: int = 300, max_ttl_secs: int = 900,
                 clock: Callable[[], float] = time.time) -> None:
        self.ttl_secs = ttl_secs
        self.max_ttl_secs = max_ttl_secs
        self.clock = clock
        self._items: dict[str, Confirmation] = {}

    def create(self, command_id: str, risk_level: str, args_hash: str,
               change_preview: list[ChangeItem] | None = None,
               impact_scope: str = "", rollback_desc: str = "",
               channel: str = "text", ttl_secs: int | None = None) -> Confirmation:
        strength = required_confirmation(risk_level)
        ttl = self.ttl_secs if ttl_secs is None else ttl_secs
        ttl = max(1, min(int(ttl), self.max_ttl_secs))
        item = Confirmation(
            confirmation_id=f"cfm-{uuid.uuid4().hex[:12]}",
            command_id=command_id,
            risk_level=risk_level,
            confirmation_strength=strength,
            args_hash=args_hash,
            expires_at=self.clock() + ttl,
            change_preview=change_preview or [],
            impact_scope=impact_scope,
            rollback_desc=rollback_desc,
            decision="approved" if strength == "none" else "pending",
            channel=channel,
        )
        self._items[item.confirmation_id] = item
        return item

    def get(self, confirmation_id: str) -> Confirmation:
        item = self._items.get(confirmation_id)
        if item is None:
            raise KeyError(f"确认单不存在：{confirmation_id}")
        return item

    def _check_params(self, item: Confirmation, current_args_hash: str | None) -> None:
        if current_args_hash is not None and current_args_hash != item.args_hash:
            raise ConfirmParamChanged("参数已变更，请重新确认")

    def approve(self, confirmation_id: str, confirmer: str,
                current_args_hash: str | None = None) -> Confirmation:
        item = self.get(confirmation_id)
        if self.clock() > item.expires_at:
            item.decision = "expired"
            raise ConfirmExpired("确认单已过期，请重新发起")
        self._check_params(item, current_args_hash)
        if item.decision == "approved":
            return item
        if item.decision != "pending":
            raise ConfirmNotPending(f"确认单状态为 {item.decision}，不可确认")
        item.decision = "approved"
        item.confirmer = confirmer
        return item

    def verify(self, confirmation_id: str,
               current_args_hash: str | None = None) -> Confirmation:
        item = self.get(confirmation_id)
        if self.clock() > item.expires_at:
            item.decision = "expired"
            raise ConfirmExpired("确认单已过期，请重新发起")
        self._check_params(item, current_args_hash)
        if item.decision != "approved":
            raise ConfirmNotPending(f"确认单尚未批准（当前 {item.decision}）")
        return item

    def reject(self, confirmation_id: str, confirmer: str) -> Confirmation:
        item = self.get(confirmation_id)
        item.decision = "rejected"
        item.confirmer = confirmer
        return item
