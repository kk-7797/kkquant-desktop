"""HTTP 采集抽象（默认不联网）。

``NullFetcher`` 表示未配置（任何调用即报不可用）；``InMemoryFetcher`` 供单测注入；
``HttpxFetcher`` 才真正联网，且必须显式构造并可选主机白名单。
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol
from urllib.parse import urlparse

__all__ = ["HttpFetcher", "FetcherUnavailable", "NullFetcher",
           "InMemoryFetcher", "HttpxFetcher"]


class HttpFetcher(Protocol):
    async def get_json(self, url: str) -> dict[str, Any]: ...


class FetcherUnavailable(RuntimeError):
    """采集器未配置/主机不在白名单/网络失败。"""


class NullFetcher:
    async def get_json(self, url: str) -> dict[str, Any]:
        raise FetcherUnavailable("未配置 HTTP 采集器（默认不联网）")


class InMemoryFetcher:
    def __init__(self, routes: Mapping[str, dict[str, Any]]) -> None:
        self._routes = dict(routes)
        self.calls: list[str] = []

    async def get_json(self, url: str) -> dict[str, Any]:
        self.calls.append(url)
        if url not in self._routes:
            raise FetcherUnavailable(f"未预置路由：{url}")
        return self._routes[url]


class HttpxFetcher:
    def __init__(self, timeout: float = 5.0,
                 allowed_hosts: set[str] | None = None) -> None:
        self.timeout = timeout
        self.allowed_hosts = allowed_hosts

    async def get_json(self, url: str) -> dict[str, Any]:
        host = urlparse(url).hostname or ""
        if self.allowed_hosts is not None and host not in self.allowed_hosts:
            raise FetcherUnavailable(f"主机不在白名单：{host}")
        import httpx

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.json()
