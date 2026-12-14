"""计算结果的统一信封。

为什么所有函数都返回信封而不是裸数字：量化结论里的每个数都要能回答
「算没算出来、单位是什么、为什么没有」三个问题。裸 ``None`` 和裸 ``0``
分不清「缺数据」与「真的是零」，最终会变成报告里一个看着正常的错数。

三态与项目既有口径一致：

* ``ok``：有有限数值；
* ``not_meaningful``：公式在该输入域无意义（分母 ≤ 0、缺季、样本不足），
  ``value`` 为 ``None``，``reason`` 说明原因；
* ``error``：输入非法（缺失 / 布尔 / 非有限数 / 单位未知 / 越界）。

返回树任何位置都不允许出现 ``inf`` / ``NaN``：``ok()`` 落盘前递归扫一遍，
发现即整体转 ``error``，避免下游 JSON 序列化时才炸。
"""
from __future__ import annotations

import functools
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .display import format_value

__all__ = [
    "STATUS_OK", "STATUS_NOT_MEANINGFUL", "STATUS_ERROR",
    "CalcError", "CalcResult", "ok", "not_meaningful", "error", "calc_function",
]

STATUS_OK = "ok"
STATUS_NOT_MEANINGFUL = "not_meaningful"
STATUS_ERROR = "error"

_MAX_DEPTH = 6


class CalcError(ValueError):
    """输入不合法。``kind`` 沿用取数层的错误分类，便于界面归类展示。"""

    def __init__(self, message: str, *, kind: str = "bad_input") -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class CalcResult:
    status: str
    value: float | int | None
    unit: str = ""
    display: str | None = None
    reason: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "value": self.value,
            "unit": self.unit,
            "display": self.display,
            "reason": self.reason,
            "details": self.details,
        }


def _walk_finite(node: Any, depth: int = 0) -> None:
    if depth > _MAX_DEPTH:
        raise CalcError("结果嵌套过深，无法确认是否含非有限数", kind="nonfinite_output")
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        if not math.isfinite(node):
            raise CalcError("结果含 inf / NaN", kind="nonfinite_output")
        return
    if isinstance(node, dict):
        for value in node.values():
            _walk_finite(value, depth + 1)
        return
    if isinstance(node, (list, tuple)):
        for value in node:
            _walk_finite(value, depth + 1)


def ok(value: float | int, unit: str = "", *, details: dict[str, Any] | None = None,
       display: str | None = None) -> CalcResult:
    """构造 ``ok`` 结果；``display`` 缺省时按单位自动格式化。

    非有限数不让它变成异常冒泡：转成 ``error`` 信封，调用方与界面都能按统一
    口径展示，不会在 JSON 序列化时才炸。
    """
    try:
        _walk_finite(value)
        if details:
            _walk_finite(details)
    except CalcError as exc:
        return error(str(exc), kind=exc.kind, function=None)
    if display is None:
        display = format_value(value, unit)
    return CalcResult(status=STATUS_OK, value=value, unit=unit, display=display,
                      reason=None, details=details or {})


def not_meaningful(reason: str, *, unit: str = "",
                   details: dict[str, Any] | None = None) -> CalcResult:
    if details:
        _walk_finite(details)
    return CalcResult(status=STATUS_NOT_MEANINGFUL, value=None, unit=unit,
                      display=None, reason=reason, details=details or {})


def error(reason: str, *, kind: str = "bad_input",
          function: str | None = None) -> CalcResult:
    details: dict[str, Any] = {"kind": kind}
    if function:
        details["function"] = function
    return CalcResult(status=STATUS_ERROR, value=None, unit="", display=None,
                      reason=reason, details=details)


F = Callable[..., CalcResult]


def calc_function(name: str) -> Callable[[F], F]:
    """把 ``CalcError`` 转成 ``error`` 信封；未预料的异常标 ``internal_error``。"""

    def decorate(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> CalcResult:
            try:
                return fn(*args, **kwargs)
            except CalcError as exc:
                return error(str(exc), kind=exc.kind, function=name)
            except (TypeError, ValueError, ArithmeticError) as exc:
                return error(f"{type(exc).__name__}: {exc}", kind="internal_error",
                             function=name)

        return wrapper  # type: ignore[return-value]

    return decorate
