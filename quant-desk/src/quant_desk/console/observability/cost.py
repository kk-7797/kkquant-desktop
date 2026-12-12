"""LLM 成本/配额与 Agent 面七项指标（REQ-AGT-38）。

七项：工具调用数、成功率、P95 时延、拒绝数、确认拒绝数、回滚次数、LLM 成本。
超日配额拒绝新请求并提示配额用尽。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

__all__ = ["LlmCostRecord", "CostTracker", "QuotaResult", "QuotaManager", "AgentMetrics"]


@dataclass
class LlmCostRecord:
    user: str
    tenant: str
    prompt_tokens: int
    completion_tokens: int
    cost: float
    at: float = field(default_factory=time.time)


class CostTracker:
    def __init__(self, price_in_per_1k: float = 0.001,
                 price_out_per_1k: float = 0.002) -> None:
        self.price_in_per_1k = price_in_per_1k
        self.price_out_per_1k = price_out_per_1k
        self._records: list[LlmCostRecord] = []

    def record(self, user: str, tenant: str, prompt_tokens: int,
               completion_tokens: int) -> float:
        cost = (prompt_tokens / 1000) * self.price_in_per_1k + \
               (completion_tokens / 1000) * self.price_out_per_1k
        self._records.append(LlmCostRecord(user, tenant, prompt_tokens,
                                           completion_tokens, cost))
        return cost

    def total_cost(self, user: str | None = None) -> float:
        return round(sum(r.cost for r in self._records
                         if user is None or r.user == user), 6)

    def total_tokens(self, user: str | None = None) -> int:
        return sum(r.prompt_tokens + r.completion_tokens for r in self._records
                   if user is None or r.user == user)

    def summary(self, user: str | None = None) -> dict:
        calls = len([r for r in self._records if user is None or r.user == user])
        return {
            "calls": calls,
            "tokens": self.total_tokens(user),
            "cost": self.total_cost(user),
        }


@dataclass
class QuotaResult:
    allowed: bool
    reason: str = ""


class QuotaManager:
    def __init__(self, daily_limit_cost: float = 100.0) -> None:
        self.daily_limit_cost = daily_limit_cost

    def check(self, spent: float) -> QuotaResult:
        if spent >= self.daily_limit_cost:
            return QuotaResult(False, "今日 LLM 配额已用尽，请稍后再试")
        return QuotaResult(True)


class AgentMetrics:
    def __init__(self) -> None:
        self.tool_calls = 0
        self.tool_success = 0
        self.latencies_ms: list[int] = []
        self.denials = 0
        self.confirm_rejections = 0
        self.rollbacks = 0
        self.llm_cost = 0.0

    def record_tool(self, ok: bool, latency_ms: int) -> None:
        self.tool_calls += 1
        if ok:
            self.tool_success += 1
        self.latencies_ms.append(latency_ms)

    def record_denial(self) -> None:
        self.denials += 1

    def record_confirm_rejection(self) -> None:
        self.confirm_rejections += 1

    def record_rollback(self) -> None:
        self.rollbacks += 1

    def record_llm_cost(self, cost: float) -> None:
        self.llm_cost = round(self.llm_cost + cost, 6)

    def _p95(self) -> int:
        if not self.latencies_ms:
            return 0
        ordered = sorted(self.latencies_ms)
        index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
        return ordered[index]

    def snapshot(self) -> dict:
        success_rate = (self.tool_success / self.tool_calls) if self.tool_calls else 0.0
        return {
            "tool_calls": self.tool_calls,
            "success_rate": round(success_rate, 4),
            "p95_latency_ms": self._p95(),
            "denials": self.denials,
            "confirm_rejections": self.confirm_rejections,
            "rollbacks": self.rollbacks,
            "llm_cost": self.llm_cost,
        }
