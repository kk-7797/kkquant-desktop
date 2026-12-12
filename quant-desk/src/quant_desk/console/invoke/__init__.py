"""能力调用与降级（REQ-AGT-44 降级一致、REQ-AGT-12 复用闸门）。"""

from __future__ import annotations

from .degrade import (
    FIRST_RESPONSE_BUDGET_MS,
    MAX_TOOL_ITERATIONS,
    ORCH_OVERHEAD_BUDGET_MS,
    DegradePolicy,
    DegradeResult,
)
from .local_read import LocalReadInvoker, ReadInvoker, ReadUnavailable

__all__ = [
    "FIRST_RESPONSE_BUDGET_MS",
    "MAX_TOOL_ITERATIONS",
    "ORCH_OVERHEAD_BUDGET_MS",
    "DegradePolicy",
    "DegradeResult",
    "LocalReadInvoker",
    "ReadInvoker",
    "ReadUnavailable",
]
