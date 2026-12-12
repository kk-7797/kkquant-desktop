"""复用量化系统既有 Agent 只读工具面（REQ-AGT-12、44）。

不重写 ReAct：把控制面只读能力转成对 ``AgentService.chat`` 的调用，并保持
``AGENT_TOOL_NAMES`` 白名单硬门（不在白名单一律拒绝）。
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

__all__ = ["AgentChatReadInvoker"]

ChatCallable = Callable[[str], Awaitable[Any]]


class AgentChatReadInvoker:
    def __init__(self, chat: ChatCallable,
                 allowed_tools: frozenset[str] | None = None,
                 name_map: dict[str, str] | None = None) -> None:
        self.chat = chat
        self._allowed = allowed_tools
        self.name_map = name_map or {}

    def allowed_tools(self) -> frozenset[str]:
        if self._allowed is None:
            from ...agent.llm_client import AGENT_TOOL_NAMES

            self._allowed = AGENT_TOOL_NAMES
        return self._allowed

    def tool_name(self, capability_id: str) -> str:
        return self.name_map.get(capability_id, capability_id)

    def is_allowed(self, capability_id: str) -> bool:
        return self.tool_name(capability_id) in self.allowed_tools()

    async def invoke(self, capability_id: str, args: dict[str, Any]) -> Any:
        name = self.tool_name(capability_id)
        if name not in self.allowed_tools():
            raise PermissionError(f"能力 {capability_id} 不在只读白名单")
        payload = json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
        response = await self.chat(f"只读请求：{name}，参数：{payload}")
        return getattr(response, "reply_text", response)
