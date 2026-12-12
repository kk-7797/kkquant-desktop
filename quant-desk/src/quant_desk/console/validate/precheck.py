"""只读预检（REQ-AGT-11）：目标对象存在/权限/就绪。

预检器可注入（便于单测与后续接真实上游）；缺省视为通过。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

__all__ = ["PrecheckResult", "ReadPrecheck"]

Checker = Callable[[str, dict[str, Any]], "PrecheckResult"]


@dataclass
class PrecheckResult:
    ok: bool = True
    reason: str = ""


class ReadPrecheck:
    def __init__(self, checker: Checker | None = None) -> None:
        self._checker = checker

    def check(self, capability_id: str, args: dict[str, Any]) -> PrecheckResult:
        if self._checker is None:
            return PrecheckResult(ok=True)
        return self._checker(capability_id, args or {})
