"""降级与恢复验证（REQ-AGT-43）。

断开模型/语音/上游时降级路径行为一致（同形状输出）；恢复后行为与降级前一致；
降级期间导出与审计不中断。
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

__all__ = ["RecoveryReport", "DegradeRecovery"]


@dataclass
class RecoveryReport:
    degraded_used: bool
    recovered: bool
    export_ok: bool
    audit_ok: bool
    same_shape: bool = True
    details: dict[str, Any] = field(default_factory=dict)


def _safe(fn: Callable[[], Any] | None) -> bool:
    if fn is None:
        return True
    try:
        fn()
        return True
    except Exception:  # noqa: BLE001 - 导出/审计任一失败即视为不通过
        return False


def _shape(value: Any) -> Any:
    if isinstance(value, dict):
        return set(value.keys())
    return type(value)


class DegradeRecovery:
    async def run(self, primary: Callable[[], Awaitable[Any]],
                  fallback: Callable[[], Awaitable[Any]],
                  export_fn: Callable[[], Any] | None = None,
                  audit_fn: Callable[[], Any] | None = None) -> RecoveryReport:
        degraded_used = False
        error = ""
        try:
            value = await primary()
        except Exception as exc:  # noqa: BLE001 - 主路径异常即降级
            degraded_used = True
            error = str(exc)
            value = await fallback()

        export_ok = _safe(export_fn)
        audit_ok = _safe(audit_fn)

        recovered = False
        recovered_value: Any = None
        try:
            recovered_value = await primary()
            recovered = True
        except Exception:  # noqa: BLE001 - 恢复失败如实记录
            recovered = False

        same_shape = True
        if degraded_used and recovered:
            same_shape = _shape(value) == _shape(recovered_value)

        return RecoveryReport(
            degraded_used=degraded_used,
            recovered=recovered,
            export_ok=export_ok,
            audit_ok=audit_ok,
            same_shape=same_shape,
            details={"error": error},
        )
