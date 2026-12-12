"""OpenAPI 采集适配器（REQ-AGT-05）：拉取各服务 ``/openapi.json`` 并合并。

单服务不可达只记入 ``errors``，不影响其它来源采集。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ...catalog.collector import collect_from_openapi
from ...catalog.merger import MergeResult, merge_routes
from .fetcher import HttpFetcher

__all__ = ["OpenApiCollectResult", "OpenApiCollector"]


@dataclass
class OpenApiCollectResult:
    merge: MergeResult
    errors: dict[str, str] = field(default_factory=dict)


class OpenApiCollector:
    def __init__(self, fetcher: HttpFetcher,
                 sources: Mapping[str, str]) -> None:
        self.fetcher = fetcher
        self.sources = dict(sources)

    async def collect(self) -> OpenApiCollectResult:
        routes = []
        errors: dict[str, str] = {}
        for source_system, url in self.sources.items():
            try:
                spec = await self.fetcher.get_json(url)
            except Exception as exc:  # noqa: BLE001 - 单服务失败不影响其它来源
                errors[source_system] = f"{type(exc).__name__}: {exc}"
                continue
            routes.extend(collect_from_openapi(spec, source_system))
        return OpenApiCollectResult(merge=merge_routes(routes), errors=errors)
