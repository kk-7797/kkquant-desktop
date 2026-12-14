"""风控契约（S3 / B3）：归一化后的持仓行。

风险计算仍在私有 ``risk`` 模块；客户端构造持仓行后经内核句柄计算。
"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = ["PositionRow"]


@dataclass
class PositionRow:
    """归一化后的一行持仓。价格类字段缺失就是 ``None``，不用 0 顶替。

    ``quote_status`` 是行情侧的时效判定（``fresh`` / ``pre_open`` / ``stale`` /
    ``unknown``，见 ``data.quote_freshness``）。空串表示「本次没判定」，与
    ``unknown`` 区分：前者保持存量行为（照常计入），后者是判过但没结论。
    """

    symbol: str
    qty: float
    avg_cost: float | None = None
    price: float | None = None
    prev_close: float | None = None
    market_value: float | None = None
    quote_status: str = ""
    quote_date: str | None = None

    @property
    def cost_value(self) -> float | None:
        return self.avg_cost * self.qty if self.avg_cost is not None else None

    @property
    def market_calc_value(self) -> float | None:
        return self.price * self.qty if self.price is not None else None
