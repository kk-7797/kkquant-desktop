"""Prometheus 指标导出（REQ-AGT-18、38）。

把监控快照渲染为 Prometheus 文本格式；缺失值跳过，不影响其它指标。
"""
from __future__ import annotations

from typing import Any

__all__ = ["render_prometheus", "PrometheusExporter"]


def _sanitize(name: str) -> str:
    return name.replace(".", "_").replace("-", "_").replace("/", "_")


def render_prometheus(values: dict[str, Any]) -> str:
    lines: list[str] = []
    for name, value in sorted(values.items()):
        if value is None:
            continue
        metric = _sanitize(name)
        lines.append(f"# HELP {metric} {metric}")
        lines.append(f"# TYPE {metric} gauge")
        lines.append(f"{metric} {value}")
    return "\n".join(lines) + ("\n" if lines else "")


class PrometheusExporter:
    def __init__(self, collector: Any, adapters: dict[str, Any]) -> None:
        self.collector = collector
        self.adapters = adapters

    async def render(self) -> str:
        result = await self.collector.collect(self.adapters)
        return render_prometheus(result.values)
