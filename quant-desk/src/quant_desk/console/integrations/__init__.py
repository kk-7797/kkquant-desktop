"""联调适配层（M0～M6 真实接线前置，默认不联网、可注入）。

这些适配器只做"把控制面接到真实上游"的薄胶水；单元测试使用注入的 fake，
不会主动发起任何网络请求。真实联调时替换注入实现与提供地址/凭据即可。
"""

from __future__ import annotations

from .agent_read import AgentChatReadInvoker
from .fetcher import (
    FetcherUnavailable,
    HttpFetcher,
    HttpxFetcher,
    InMemoryFetcher,
    NullFetcher,
)
from .openapi import OpenApiCollector, OpenApiCollectResult
from .prometheus import PrometheusExporter, render_prometheus
from .speech import HttpAsrGateway, HttpTtsGateway
from .trade_executor import AgentToolExecutorAdapter

__all__ = [
    "AgentChatReadInvoker",
    "FetcherUnavailable",
    "HttpFetcher",
    "HttpxFetcher",
    "InMemoryFetcher",
    "NullFetcher",
    "OpenApiCollectResult",
    "OpenApiCollector",
    "PrometheusExporter",
    "render_prometheus",
    "HttpAsrGateway",
    "HttpTtsGateway",
    "AgentToolExecutorAdapter",
]
