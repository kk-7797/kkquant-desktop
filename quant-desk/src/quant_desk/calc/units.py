"""金额单位与归一。

取数层按源原样输出单位（腾讯市值可能是亿元、东财是元、财务累计值是元），
**换算只在这里发生**：跨单位运算前先归一到基本单位「元」，未知单位直接报错，
不猜、不默认按元处理。

第一版只认人民币单位；美元 / 港元要等跨市场能力进来时再加币种字段，
加的时候必须同时带汇率，不允许「币种不同但静默相除」。
"""
from __future__ import annotations

from typing import Any

from .result import CalcError

__all__ = ["MONEY_UNITS", "EPS_UNITS", "to_base", "is_money_unit", "as_number"]

MONEY_UNITS: dict[str, float] = {"元": 1.0, "万元": 1e4, "亿元": 1e8}
EPS_UNITS: dict[str, float] = {"元/股": 1.0}


def is_money_unit(unit: str | None) -> bool:
    return bool(unit) and unit in MONEY_UNITS


def as_number(label: str, value: Any) -> float:
    """严格取数：拒绝 ``None`` / 布尔 / 字符串 / 非有限数。

    布尔必须单独拦：Python 里 ``True`` 是 ``int`` 的子类，``float(True) == 1.0``，
    让它混进计算会得到一个「看起来有依据」的错数。
    """
    if value is None:
        raise CalcError(f"{label} 缺失")
    if isinstance(value, bool):
        raise CalcError(f"{label} 是布尔值，不是数值")
    if isinstance(value, str):
        raise CalcError(f"{label} 是字符串，数值请先解析")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise CalcError(f"{label} 不是数值：{value!r}") from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise CalcError(f"{label} 不是有限数")
    return number


def to_base(label: str, value: Any, unit: str) -> float:
    """归一到「元」。单位未知直接报错，不做「当作元」的兜底。"""
    if not unit:
        raise CalcError(f"{label} 缺少单位")
    scale = MONEY_UNITS.get(unit)
    if scale is None:
        raise CalcError(f"{label} 单位未知：{unit!r}（只认 {'/'.join(MONEY_UNITS)}）")
    return as_number(label, value) * scale
