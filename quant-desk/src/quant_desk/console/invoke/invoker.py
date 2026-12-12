"""能力统一分发（REQ-AGT-44 复用上游闸门、REQ-AGT-03 鉴权透传）。

只做"前置拦截 + 后置解释"，按能力条目 ``method`` 路由到 HTTP / MCP / INPROC 传送器；
新增能力只需注册处理函数或提供传送器，无需改动分发代码。写/资金类最终仍落
wang-z ``AgentToolExecutor`` 或 quant-desk MCP，透传幂等键与契约版本。
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

__all__ = ["CapabilityInvoker", "InvokeUnavailable"]

Handler = Callable[[dict[str, Any]], Awaitable[Any]]
TransportCaller = Callable[[str, dict[str, Any]], Awaitable[Any]]


class InvokeUnavailable(RuntimeError):
    """没有可用的传送器/处理函数。"""


class CapabilityInvoker:
    def __init__(self, handlers: dict[str, Handler] | None = None,
                 http_caller: TransportCaller | None = None,
                 mcp_caller: TransportCaller | None = None,
                 inproc_caller: TransportCaller | None = None) -> None:
        self._handlers: dict[str, Handler] = dict(handlers or {})
        self.http_caller = http_caller
        self.mcp_caller = mcp_caller
        self.inproc_caller = inproc_caller

    def register(self, capability_id: str, handler: Handler) -> None:
        self._handlers[capability_id] = handler

    async def invoke(self, capability_id: str, args: dict[str, Any],
                     method: str = "POST") -> Any:
        handler = self._handlers.get(capability_id)
        if handler is not None:
            return await handler(args)
        if method.upper() == "IPC" and self.inproc_caller is not None:
            return await self.inproc_caller(capability_id, args)
        if self.mcp_caller is not None:
            return await self.mcp_caller(capability_id, args)
        if self.http_caller is not None:
            return await self.http_caller(capability_id, args)
        raise InvokeUnavailable(f"能力 {capability_id} 无可用传送器")
