"""成本归档（REQ-AGT-38、50）：过去 30 天按用户/租户用量报表；归档不破坏审计。"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

__all__ = ["UsageRecord", "UsageReport", "UsageArchive"]

SECONDS_PER_DAY = 86400


@dataclass
class UsageRecord:
    user: str
    tenant: str
    tokens: int
    cost: float
    at: float = field(default_factory=time.time)


@dataclass
class UsageReport:
    records: int
    total_tokens: int
    total_cost: float
    by_user: dict[str, float]
    by_tenant: dict[str, float]


class UsageArchive:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.clock = clock
        self._records: list[UsageRecord] = []

    def add(self, user: str, tenant: str, tokens: int, cost: float,
            at: float | None = None) -> UsageRecord:
        record = UsageRecord(user, tenant, tokens, cost,
                             at if at is not None else self.clock())
        self._records.append(record)
        return record

    def report(self, days: int = 30) -> UsageReport:
        cutoff = self.clock() - days * SECONDS_PER_DAY
        recent = [r for r in self._records if r.at >= cutoff]
        by_user: dict[str, float] = {}
        by_tenant: dict[str, float] = {}
        for record in recent:
            by_user[record.user] = round(by_user.get(record.user, 0.0) + record.cost, 6)
            by_tenant[record.tenant] = round(by_tenant.get(record.tenant, 0.0) + record.cost, 6)
        return UsageReport(
            records=len(recent),
            total_tokens=sum(r.tokens for r in recent),
            total_cost=round(sum(r.cost for r in recent), 6),
            by_user=by_user,
            by_tenant=by_tenant,
        )

    def archive_before(self, days: int = 90) -> list[UsageRecord]:
        cutoff = self.clock() - days * SECONDS_PER_DAY
        archived = [r for r in self._records if r.at < cutoff]
        self._records = [r for r in self._records if r.at >= cutoff]
        return archived
