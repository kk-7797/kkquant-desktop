"""异常检测与误报抑制（REQ-AGT-19）。

规则类型：``static``（静态阈值）、``baseline``（基线偏离）、``composite``（关联合并）。
抑制：同一指标 1 分钟内仅 1 个事件；启动窗口 ``SYSTEM_WARMUP_SECS=120s`` 内不推送
探测类告警；关联规则把多条合并为 1 个事件并带 ``merged_from/occurrences``。
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

__all__ = ["SYSTEM_WARMUP_SECS", "COOLDOWN_SECS", "AnomalyEvent",
           "AnomalyDetector"]

SYSTEM_WARMUP_SECS = 120
COOLDOWN_SECS = 60


@dataclass
class AnomalyEvent:
    event_id: str
    metric: str
    severity: str
    value: Any
    threshold: Any
    kind: str = "static"
    merged_from: list[str] = field(default_factory=list)
    occurrences: int = 1
    at: float = 0.0


class AnomalyDetector:
    def __init__(self, cooldown_secs: int = COOLDOWN_SECS,
                 warmup_secs: int = SYSTEM_WARMUP_SECS,
                 clock: Callable[[], float] = time.time) -> None:
        self.cooldown_secs = cooldown_secs
        self.warmup_secs = warmup_secs
        self.clock = clock
        self.started_at = self.clock()
        self._last: dict[str, AnomalyEvent] = {}

    def evaluate(self, metric: str, value: float, threshold: float, *,
                 higher_is_bad: bool = True, kind: str = "static",
                 severity: str = "warning", probe: bool = False) -> AnomalyEvent | None:
        now = self.clock()
        if probe and now - self.started_at < self.warmup_secs:
            return None
        breached = value > threshold if higher_is_bad else value < threshold
        if not breached:
            return None
        last = self._last.get(metric)
        if last is not None and now - last.at < self.cooldown_secs:
            last.occurrences += 1
            return None
        event = AnomalyEvent(
            event_id=f"evt-{uuid.uuid4().hex[:12]}",
            metric=metric, severity=severity, value=value, threshold=threshold,
            kind=kind, at=now)
        self._last[metric] = event
        return event

    def evaluate_baseline(self, metric: str, current: float, baseline: float,
                          tolerance_pct: float = 20.0,
                          higher_is_bad: bool = True) -> AnomalyEvent | None:
        if higher_is_bad:
            upper = baseline * (1 + tolerance_pct / 100)
            return self.evaluate(metric, current, upper, kind="baseline")
        lower = baseline * (1 - tolerance_pct / 100)
        return self.evaluate(metric, current, lower, higher_is_bad=False, kind="baseline")

    def merge_composite(self, events: list[AnomalyEvent],
                        metric: str, severity: str = "critical") -> AnomalyEvent | None:
        if len(events) < 2:
            return None
        return AnomalyEvent(
            event_id=f"evt-{uuid.uuid4().hex[:12]}",
            metric=metric,
            severity=severity,
            value=sum(e.occurrences for e in events),
            threshold=len(events),
            kind="composite",
            merged_from=[e.metric for e in events],
            occurrences=sum(e.occurrences for e in events),
            at=self.clock(),
        )
