"""五组监控指标注册表（REQ-AGT-18）。

五组：``service / trade / market / consistency / agent``。每条指标必须有口径说明，
采集周期 ≥10s；阈值来源区分 ``static / baseline / composite``。
"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = ["METRIC_GROUPS", "THRESHOLD_SOURCES", "MetricError",
           "MetricDefinition", "MetricsRegistry", "default_registry"]

METRIC_GROUPS = ("service", "trade", "market", "consistency", "agent")
THRESHOLD_SOURCES = ("static", "baseline", "composite")


class MetricError(ValueError):
    """指标定义非法。"""


@dataclass(frozen=True)
class MetricDefinition:
    name: str                  # 域.对象.指标
    group: str
    unit: str
    period_secs: int
    threshold_source: str
    description: str


class MetricsRegistry:
    def __init__(self) -> None:
        self._defs: dict[str, MetricDefinition] = {}

    def register(self, definition: MetricDefinition) -> None:
        if definition.group not in METRIC_GROUPS:
            raise MetricError(f"未知指标组：{definition.group}")
        if definition.threshold_source not in THRESHOLD_SOURCES:
            raise MetricError(f"未知阈值来源：{definition.threshold_source}")
        if definition.period_secs < 10:
            raise MetricError("采集周期不得小于 10s")
        if not definition.description.strip():
            raise MetricError(f"指标 {definition.name} 缺少口径说明")
        if definition.name in self._defs:
            raise MetricError(f"指标重复注册：{definition.name}")
        self._defs[definition.name] = definition

    def get(self, name: str) -> MetricDefinition:
        item = self._defs.get(name)
        if item is None:
            raise KeyError(f"指标未注册：{name}")
        return item

    def list(self, group: str | None = None) -> list[MetricDefinition]:
        items = list(self._defs.values())
        if group:
            items = [d for d in items if d.group == group]
        return sorted(items, key=lambda d: d.name)


def default_registry() -> MetricsRegistry:
    registry = MetricsRegistry()
    samples = [
        MetricDefinition("service.upstream.health", "service", "bool", 10, "static",
                         "交易/行情上游健康（1 正常，0 不可达）"),
        MetricDefinition("trade.order.success_rate", "trade", "%", 30, "baseline",
                         "委托成功率，低于基线需关注"),
        MetricDefinition("market.quote.latency_ms", "market", "ms", 10, "baseline",
                         "行情快照端到端时延"),
        MetricDefinition("consistency.reconcile.diff_count", "consistency", "count", 60,
                         "static", "对账差异条目数"),
        MetricDefinition("agent.llm.cost", "agent", "cny", 60, "static",
                         "Agent 侧 LLM 调用累计成本"),
    ]
    for item in samples:
        registry.register(item)
    return registry
