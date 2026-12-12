"""设备绑定与授权鉴权（REQ-AGT-29）。

设备必须完成绑定（bound）；未绑定/已解绑全部拒绝；绑定/解绑留审计；
音箱侧不得直连 kktrade/kkdate 管理面。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

__all__ = ["DEVICE_STATES", "FORBIDDEN_DIRECT_ROUTES", "DeviceNotBound",
           "DeviceBinding", "DeviceBindingService"]

DEVICE_STATES = ("bound", "unbound", "revoked")

# 音箱/语音侧一律不得直连这些上游管理/交易面，只能经 Agent 控制面。
FORBIDDEN_DIRECT_ROUTES = ("/v1/orders", "/v1/admin", "/v1/accounts", "/v1/lease")


class DeviceNotBound(PermissionError):
    """设备未绑定或已解绑。"""


@dataclass
class DeviceBinding:
    device_id: str
    state: str = "unbound"
    user: str = ""
    tenant: str = ""
    audit: list[dict[str, Any]] = field(default_factory=list)


class DeviceBindingService:
    def __init__(self) -> None:
        self._items: dict[str, DeviceBinding] = {}

    def get(self, device_id: str) -> DeviceBinding:
        return self._items.setdefault(device_id, DeviceBinding(device_id=device_id))

    def bind(self, device_id: str, user: str, tenant: str) -> DeviceBinding:
        item = self.get(device_id)
        item.state = "bound"
        item.user = user
        item.tenant = tenant
        item.audit.append({"action": "bind", "by": user, "at": time.time()})
        return item

    def unbind(self, device_id: str, by: str) -> DeviceBinding:
        item = self.get(device_id)
        item.state = "revoked"
        item.audit.append({"action": "unbind", "by": by, "at": time.time()})
        return item

    def require_bound(self, device_id: str) -> DeviceBinding:
        item = self.get(device_id)
        if item.state != "bound":
            raise DeviceNotBound("设备未绑定/已解绑，请先在控制面完成绑定")
        return item

    @staticmethod
    def assert_not_direct(route: str) -> None:
        if any(route.startswith(prefix) for prefix in FORBIDDEN_DIRECT_ROUTES):
            raise DeviceNotBound("音箱不得直连交易/行情管理面，请经 Agent 控制面")
