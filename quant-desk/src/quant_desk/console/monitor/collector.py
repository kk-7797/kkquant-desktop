"""指标采集适配器（REQ-AGT-18）：单服务不可达仅影响对应字段。"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from .metrics import MetricsRegistry

__all__ = ["CollectionResult", "MetricsCollector"]

Adapter = Callable[[], Awaitable[Any]]


@dataclass
class CollectionResult:
    values: dict[str, Any] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)


class MetricsCollector:
    def __init__(self, registry: MetricsRegistry) -> None:
        self.registry = registry

    async def collect(self, adapters: dict[str, Adapter]) -> CollectionResult:
        names = list(adapters)
        for name in names:
            self.registry.get(name)  # 未注册即抛 KeyError，暴露拼写错误
        tasks = [adapters[name]() for name in names]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        outcome = CollectionResult()
        for name, result in zip(names, results, strict=True):
            if isinstance(result, Exception):
                outcome.errors[name] = f"{type(result).__name__}: {result}"
                outcome.values[name] = None
            else:
                outcome.values[name] = result
        return outcome
