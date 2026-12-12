"""知识库：出处/更新时间与实时优先（REQ-AGT-33、34）。

- knowledge 条目带出处与更新时间；
- 实时接口优先：有实时值时以其为准，并标注原文档已过期；
- 无实时值时按更新时间判断文档是否过期。
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

__all__ = ["KnowledgeItem", "KnowledgeAnswer", "KnowledgeBase"]


@dataclass
class KnowledgeItem:
    item_id: str
    title: str
    content: str
    source: str
    source_type: str = "article"       # vendor | open_source | article | doc
    updated_at: float = field(default_factory=time.time)
    url: str = ""


@dataclass
class KnowledgeAnswer:
    content: str
    source: str
    source_type: str
    updated_at: float
    stale: bool = False
    used_realtime: bool = False


class KnowledgeBase:
    def __init__(self, stale_after_secs: int = 86400,
                 clock: Callable[[], float] = time.time) -> None:
        self.stale_after_secs = stale_after_secs
        self.clock = clock
        self._items: list[KnowledgeItem] = []

    def add(self, item: KnowledgeItem) -> None:
        self._items.append(item)

    def search(self, query: str, realtime_value: str | None = None,
               realtime_source: str = "") -> KnowledgeAnswer | None:
        query = query or ""
        docs = [i for i in self._items
                if query in i.title or query in i.content]
        best = max(docs, key=lambda i: i.updated_at) if docs else None

        # 实时接口优先：有实时值就以实时为准，文档标记过期。
        if realtime_value is not None:
            return KnowledgeAnswer(
                content=realtime_value,
                source=realtime_source or "realtime",
                source_type="realtime",
                updated_at=self.clock(),
                stale=best is not None,
                used_realtime=True,
            )

        if best is None:
            return None
        stale = (self.clock() - best.updated_at) > self.stale_after_secs
        return KnowledgeAnswer(
            content=best.content, source=best.source, source_type=best.source_type,
            updated_at=best.updated_at, stale=stale, used_realtime=False)
