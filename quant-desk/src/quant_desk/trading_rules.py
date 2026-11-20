"""A 股交易规则引擎（方案 4.6）。

回测与实盘共用的C用的交易规则：T+1、涨跌停、停牌、印花税、过户费、
最小变动价位、申报数量。规则可配置可开关，默认 = 真实 A 股规则。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["TradingRules", "RuleCheckResult", "TradeCost"]


@dataclass
class RuleCheckResult:
    ok: bool
    reason: str = ""


@dataclass
class TradeCost:
    commission: float = 0.0
    stamp_duty: float = 0.0
    transfer_fee: float = 0.0

    @property
    def total(self) -> float:
        return self.commission + self.stamp_duty + self.transfer_fee


@dataclass
class TradingRules:
    """A 股交易规则引擎。所有规则可开关，默认全开。"""
    enable_t_plus_1: bool = True
    enable_price_limit: bool = True
    enable_suspend: bool = True
    enable_stamp_duty: bool = True
    enable_transfer_fee: bool = True
    enable_qty_round: bool = True
    commission_rate: float = 0.0003      # 佣金万三
    stamp_duty_rate: float = 0.001       # 印花税千一（卖出）
    transfer_fee_rate: float = 0.00001   # 过$过户费十万分之一
    price_limit_pct: float = 0.10        # 涨跌停 10%
    st_price_limit_pct: float = 0.05     # ST 涨跌停 5%

    def can_buy(self, symbol: str, price: float, qty: int,
                bar: dict[str, Any] | None = None) -> RuleCheckResult:
        if self.enable_qty_round and qty % 100 != 0:
            return RuleCheckResult(False, f"买入数量 {qty} 非 100 整数倍")
        if bar and self.enable_suspend and bar.get("suspended"):
            return RuleCheckResult(False, f"{symbol} 停牌，无法买入")
        if bar and self.enable_price_limit:
            prev_close = bar.get("prev_close", 0)
            if prev_close > 0:
                limit = self._price_limit(symbol, prev_close)
                if price >= prev_close * (1 + limit):
                    return RuleCheckResult(False, f"{symbol} 涨停，买入可能废单")
        return RuleCheckResult(True)

    def can_sell(self, symbol: str, price: float, qty: int,
                 position: dict[str, Any] | None = None,
                 bar: dict[str, Any] | None = None) -> RuleCheckResult:
        if self.enable_t_plus_1 and position:
            available = position.get("available_qty", 0)
            if available < qty:
                return RuleCheckResult(
                    False, f"T+1：可用 {available} < 卖出 {qty}（当日买入不可卖）")
        if bar and self.enable_suspend and bar.get("suspended"):
            return RuleCheckResult(False, f"{symbol} 停牌，无法卖出")
        if bar and self.enable_price_limit:
            prev_close = bar.get("prev_close", 0)
            if prev_close > 0:
                limit = self._price_limit(symbol, prev_close)
                if price <= prev_close * (1 - limit):
                    return RuleCheckResult(False, f"{symbol} 跌停，卖出可能废单")
        return RuleCheckResult(True)

    def compute_cost(self, value: float, side: str) -> TradeCost:
        commission = max(value * self.commission_rate, 5.0)
        stamp = value * self.stamp_duty_rate if side == "sell" and self.enable_stamp_duty else 0.0
        transfer = value * self.transfer_fee_rate if self.enable_transfer_fee else 0.0
        return TradeCost(commission=round(commission, 2),
                         stamp_duty=round(stamp, 2),
                         transfer_fee=round(transfer, 2))

    def round_price(self, price: float) -> float:
        """A 股最小变动价位 0.01 元。"""
        return round(price, 2)

    def _price_limit(self, symbol: str, prev_close: float) -> float:
        if symbol.startswith("ST") or symbol.startswith("*ST"):
            return self.st_price_limit_pct
        return self.price_limit_pct

    def summary(self) -> dict[str, Any]:
        return {
            "t_plus_1": self.enable_t_plus_1,
            "price_limit": self.enable_price_limit,
            "suspend": self.enable_suspend,
            "stamp_duty": self.enable_stamp_duty,
            "transfer_fee": self.enable_transfer_fee,
            "qty_round": self.enable_qty_round,
            "commission_rate": self.commission_rate,
            "stamp_duty_rate": self.stamp_duty_rate,
        }
