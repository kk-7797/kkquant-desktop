"""只读调用薄封装（REQ-AGT-44 复用优先）。

真正的只读执行复用既有 ``quant_desk.agent.chat`` / ``mcp_server`` 的只读工具面；
本类只维护"能力 id → 处理函数"注册表，避免在控制面重复实现 ReAct 与白名单。
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

__all__ = ["ReadInvoker", "ReadUnavailable", "LocalReadInvoker"]


class ReadUnavailable(RuntimeError):
    """只读调用不可用（LLM/上游不可达），应触发降级。"""


class ReadInvoker(Protocol):
    async def invoke(self, capability_id: str, args: dict[str, Any]) -> Any: ...


Handler = Callable[[dict[str, Any]], Awaitable[Any]]


class LocalReadInvoker:
    def __init__(self, handlers: dict[str, Handler] | None = None) -> None:
        self._handlers: dict[str, Handler] = dict(handlers or {})

    def register(self, capability_id: str, handler: Handler) -> None:
        self._handlers[capability_id] = handler

    def can(self, capability_id: str) -> bool:
        return capability_id in self._handlers

    async def invoke(self, capability_id: str, args: dict[str, Any]) -> Any:
        handler = self._handlers.get(capability_id)
        if handler is None:
            raise ReadUnavailable(f"只读能力未接线：{capability_id}")
        return await handler(args)
