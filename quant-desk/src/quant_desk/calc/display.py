"""展示层格式化（确定性，不影响 ``value``）。

规则与报告纪律一致：正文照抄 ``display``，不复述原始浮点。派生倍数写
「37.40 倍」而不是「37.397700293773134」；金额按量级换到 亿 / 万；比率按
百分比展示。``value`` 仍是复算与绑定的唯一真理源。
"""
from __future__ import annotations

__all__ = ["format_value", "MONEY_SCALES"]

MONEY_SCALES: tuple[tuple[float, str], ...] = ((1e8, "亿"), (1e4, "万"), (1.0, ""))


def _sig(value: float, digits: int = 4) -> str:
    """按有效数字格式化，去掉尾随的 0。"""
    if value == 0:
        return "0"
    text = f"{value:.{digits}g}"
    return text


def _money(value: float) -> str:
    for scale, label in MONEY_SCALES:
        if abs(value) >= scale:
            return f"{value / scale:.2f} {label}元"
    return f"{value:.2f} 元"


def format_value(value: float | int | None, unit: str) -> str | None:
    if value is None:
        return None
    number = float(value)
    if unit == "元":
        return _money(number)
    if unit == "倍":
        return f"{number:.2f} 倍"
    if unit == "元/股":
        return f"{number:.2f} 元/股"
    if unit == "小数":
        return f"{number * 100:.2f}%"
    if unit == "%":
        return f"{number:.2f}%"
    if unit == "期":
        return f"{round(number)} 期"
    if unit in ("年", "岁"):
        return f"{number:.2f} {unit}"
    if abs(number) >= 1:
        return f"{number:.2f}"
    return _sig(number)
