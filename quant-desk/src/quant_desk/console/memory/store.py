"""记忆分层、可删除与 system_fact 只读视图（REQ-AGT-31～34、46）。

四类分层：``session / preference / system_fact / knowledge``。
- system_fact 以能力目录当前版为准（只读，禁止写入）；
- 用户可查看/删除自己的记忆（软删 + 审计，删除即时生效）；
- 敏感字段禁写；本地内存优先，可降级关键词检索（无外部依赖亦可工作）。
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ..masking import SENSITIVE_KEYS

__all__ = ["MEMORY_CATEGORIES", "MemoryRejected", "MemoryItem",
           "MemoryStore", "system_facts"]

MEMORY_CATEGORIES = ("session", "preference", "system_fact", "knowledge")


class MemoryRejected(ValueError):
    """不允许的记忆写入（敏感字段 / system_fact）。"""


@dataclass
class MemoryItem:
    item_id: str
    category: str
    tenant: str
    user: str
    key: str
    value: Any
    source: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    deleted: bool = False
    audit: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "category": self.category,
            "tenant": self.tenant,
            "user": self.user,
            "key": self.key,
            "value": self.value,
            "source": self.source,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class MemoryStore:
    def __init__(self) -> None:
        self._items: dict[str, MemoryItem] = {}

    def put(self, category: str, tenant: str, user: str, key: str,
            value: Any, source: str = "") -> MemoryItem:
        if category not in MEMORY_CATEGORIES:
            raise MemoryRejected(f"未知记忆分类：{category}")
        if category == "system_fact":
            raise MemoryRejected("system_fact 以能力目录为准，禁止写入")
        if key.strip().lower() in SENSITIVE_KEYS:
            raise MemoryRejected(f"敏感字段禁止写入：{key}")
        existing = next((i for i in self._items.values()
                         if not i.deleted and i.category == category and i.tenant == tenant
                         and i.user == user and i.key == key), None)
        if existing is not None:
            existing.value = value
            existing.source = source
            existing.updated_at = time.time()
            return existing
        item = MemoryItem(
            item_id=f"mem-{uuid.uuid4().hex[:12]}", category=category,
            tenant=tenant, user=user, key=key, value=value, source=source)
        self._items[item.item_id] = item
        return item

    def get(self, item_id: str) -> MemoryItem:
        item = self._items.get(item_id)
        if item is None:
            raise KeyError(f"记忆不存在：{item_id}")
        return item

    def list(self, category: str | None = None, tenant: str | None = None,
             user: str | None = None) -> list[MemoryItem]:
        items = [i for i in self._items.values() if not i.deleted]
        if category:
            items = [i for i in items if i.category == category]
        if tenant:
            items = [i for i in items if i.tenant == tenant]
        if user:
            items = [i for i in items if i.user == user]
        return sorted(items, key=lambda i: i.updated_at, reverse=True)

    def search(self, keyword: str, tenant: str | None = None,
               user: str | None = None) -> list[MemoryItem]:
        items = self.list(tenant=tenant, user=user)
        return [i for i in items if keyword in i.key or keyword in str(i.value)]

    def soft_delete(self, item_id: str, requester: str) -> MemoryItem:
        item = self.get(item_id)
        item.deleted = True
        item.audit.append({"action": "delete", "by": requester, "at": time.time()})
        return item


def system_facts(entries: list[Any]) -> dict[str, dict[str, Any]]:
    """把能力目录当前版投影为只读 system_fact 视图。"""
    return {
        entry.capability_id: {
            "risk_level": entry.risk_level,
            "required_scope": entry.required_scope,
            "source_system": entry.source_system,
        }
        for entry in entries
    }
