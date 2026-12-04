"""A 股交易费用口径：佣金、印花税、过户费。

为什么单独一层：
- 佣金/最低佣金/印花税/过户费因券商账户而异，不能写死在策略或账本里；
- 模拟盘要按账户费率真实扣现金，信号台账要能展示"这笔按什么费率算的"；
- 实盘成交回执目前没有逐笔费用字段，只能用账户费率估算，必须明确标记
  ``estimated``，不能冒充券商实扣。

费率单位统一用小数（0.0003 = 万三），展示时再转成"万/十万分之"。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

__all__ = ["FeeProfile", "TradeFee", "ZERO_FEE"]


@dataclass(frozen=True)
class FeeProfile:
    """一个资金账户的费率快照。"""

    commission_rate: float = 0.0003
    min_commission: float = 5.0
    stamp_duty_rate: float = 0.001
    transfer_fee_rate: float = 0.00001

    def normalized(self) -> "FeeProfile":
        """把外部输入收口到合理区间，避免负费率/离谱费率把账算穿。"""
        return FeeProfile(
            commission_rate=_rate(self.commission_rate, 0.0003),
            min_commission=max(0.0, _num(self.min_commission, 5.0)),
            stamp_duty_rate=_rate(self.stamp_duty_rate, 0.001),
            transfer_fee_rate=_rate(self.transfer_fee_rate, 0.00001),
        )

    def compute(self, value: float, side: str) -> "TradeFee":
        value = max(0.0, _num(value, 0.0))
        if value <= 0:
            return ZERO_FEE
        commission = max(value * self.commission_rate, self.min_commission)
        stamp = value * self.stamp_duty_rate if side == "sell" else 0.0
        transfer = value * self.transfer_fee_rate
        return TradeFee(
            commission=round(commission, 2),
            stamp_duty=round(stamp, 2),
            transfer_fee=round(transfer, 2),
        )

    def to_dict(self) -> dict[str, float]:
        return asdict(self.normalized())

    def label(self) -> str:
        """给界面用的一句话费率说明。"""
        p = self.normalized()
        return (
            f"佣金{_rate_label(p.commission_rate)}（最低 {p.min_commission:.2f} 元）"
            f" · 印花税{_rate_label(p.stamp_duty_rate)}（卖出）"
            f" · 过户费{_rate_label(p.transfer_fee_rate)}（双边）"
        )


@dataclass(frozen=True)
class TradeFee:
    commission: float = 0.0
    stamp_duty: float = 0.0
    transfer_fee: float = 0.0

    @property
    def total(self) -> float:
        return round(self.commission + self.stamp_duty + self.transfer_fee, 2)

    def to_dict(self) -> dict[str, float]:
        return {
            "commission": round(self.commission, 2),
            "stamp_duty": round(self.stamp_duty, 2),
            "transfer_fee": round(self.transfer_fee, 2),
            "total_fee": self.total,
        }


ZERO_FEE = TradeFee()


def _num(value: Any, default: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if out != out or out in (float("inf"), float("-inf")):
        return default
    return out


def _rate(value: Any, default: float) -> float:
    out = _num(value, default)
    # 单边费率超过 1% 基本可以判定填错；宁可回退默认值也不按错费率算钱
    if out < 0 or out > 0.01:
        return default
    return out


def _rate_label(rate: float) -> str:
    rate = _rate(rate, 0.0)
    if rate <= 0:
        return "0"
    wan = rate * 10_000
    if wan >= 0.1:
        text = f"{wan:.4f}".rstrip("0").rstrip(".")
        return f"万{text}"
    text = f"{rate * 100_000:.4f}".rstrip("0").rstrip(".")
    return f"十万分之{text}"
