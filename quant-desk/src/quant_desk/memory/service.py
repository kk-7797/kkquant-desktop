"""记忆业务逻辑：异步包装 + incident 不可删除约束。"""
from __future__ import annotations

import asyncio

from .models import Memory, MemoryCreate, MemoryUpdate
from .store import MemoryStore

__all__ = ["MemoryService"]


class MemoryService:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    async def create(self, req: MemoryCreate, *,
                     owner_scope: str = "GUEST") -> Memory:
        # owner_scope 必须透传：游客与个人空间共库，漏传会 TypeError（/api/memory 500）
        return await asyncio.to_thread(
            self.store.create, req, owner_scope=owner_scope)

    async def get(self, memory_id: str) -> Memory | None:
        return await asyncio.to_thread(self.store.get, memory_id)

    async def list(self, *, category: str | None = None,
                   include_expired: bool = False,
                   owner_scope: str | None = None,
                   all_owners: bool = False) -> list[Memory]:
        """``all_owners``：记忆按"本机单用户资产"看，不分游客/个人空间。

        Agent 通过 MCP 写入的记忆没有归属头（落 GUEST），个人空间的界面若按
        PERSON 过滤就一条也看不到——所以人看记忆的入口统一传 ``all_owners=True``。
        """
        return await asyncio.to_thread(
            self.store.list, category=category, include_expired=include_expired,
            owner_scope=None if all_owners else owner_scope)

    async def update(self, memory_id: str, req: MemoryUpdate, *,
                     owner_scope: str | None = None) -> Memory | None:
        ok = await asyncio.to_thread(
            self.store.update, memory_id, req, owner_scope=owner_scope)
        if not ok:
            return None
        return await self.get(memory_id)

    async def delete(self, memory_id: str, *,
                     owner_scope: str | None = None,
                     all_owners: bool = False) -> bool:
        return await asyncio.to_thread(
            self.store.delete, memory_id,
            owner_scope=None if all_owners else owner_scope)
