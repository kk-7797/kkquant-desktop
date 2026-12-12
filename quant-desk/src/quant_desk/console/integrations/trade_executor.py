"""写/资金类执行适配（REQ-AGT-03、44）：透传幂等键与契约版本到上游闸门。

真实实现对接 wang-z ``AgentToolExecutor`` 或 kktrade HTTP；此处以注入的
``execute`` 作为传输函数，避免控制面重复实现 scope/幂等/限流/双签。
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

__all__ = ["AgentToolExecutorAdapter"]

ExecutorCall = Callable[[str, dict[str, Any], dict[str, str]], Awaitable[Any]]
ContextProvider = Callable[[], dict[str, str]]


class AgentToolExecutorAdapter:
    def __init__(self, execute: ExecutorCall,
                 context_provider: ContextProvider | None = None) -> None:
        self.execute = execute
        self.context_provider = context_provider

    async def invoke(self, capability_id: str, args: dict[str, Any],
                     method: str = "POST") -> Any:
        context = self.context_provider() if self.context_provider is not None else {}
        context.setdefault("contractVersion", "v1")
        context.setdefault("idempotencyKey", "")
        return await self.execute(capability_id, args, context)
