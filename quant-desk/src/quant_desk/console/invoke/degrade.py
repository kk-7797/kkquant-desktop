"""无 LLM 降级路径与预算约束（REQ-AGT-44、spec §4.1/§4.2）。

LLM 不可用/超时：1 次重试后降级到确定性关键词路由，并明确标注"降级模式"，
不静默失败。只读首响 ≤2s、编排额外开销 ≤500ms、工具轮次 ≤6。
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

__all__ = [
    "MAX_TOOL_ITERATIONS",
    "FIRST_RESPONSE_BUDGET_MS",
    "ORCH_OVERHEAD_BUDGET_MS",
    "DegradeResult",
    "DegradePolicy",
]

MAX_TOOL_ITERATIONS = 6
FIRST_RESPONSE_BUDGET_MS = 2000
ORCH_OVERHEAD_BUDGET_MS = 500

_T = TypeVar("_T")


@dataclass
class DegradeResult:
    reply: str
    skill: str = "help"
    degraded: bool = True


_KEYWORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("行情", "报价", "价格", "现价"), "market"),
    (("持仓", "仓位"), "position"),
    (("订单", "委托", "成交"), "orders"),
    (("资金", "余额", "可用"), "balance"),
    (("诊断", "分析", "回测"), "diagnose"),
)


class DegradePolicy:
    @staticmethod
    async def run(primary: Callable[[], Awaitable[_T]],
                  fallback: Callable[[], Awaitable[_T]]) -> _T:
        """执行主路径，1 次重试仍失败则走降级路径。"""
        for _ in range(2):
            try:
                return await primary()
            except Exception:  # noqa: BLE001 - 任何模型侧异常都降级
                continue
        return await fallback()

    @staticmethod
    def keyword_route(text: str) -> DegradeResult:
        lowered = (text or "").lower()
        skill = "help"
        for words, name in _KEYWORDS:
            if any(word in lowered for word in words):
                skill = name
                break
        return DegradeResult(
            reply=f"（当前为降级模式）已按「{skill}」理解你的请求，但模型不可用，"
                  "仅提供确定性结果；恢复后会自动回到完整能力。",
            skill=skill,
            degraded=True,
        )
