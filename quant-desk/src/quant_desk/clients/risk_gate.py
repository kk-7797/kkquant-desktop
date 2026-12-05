"""风控闸门：下单前的最后一道人工可控护栏（Layer 4 编排层）。

设计原则与 guling-trader 的 ``signal_risk`` 一致——**默认全关、显式开启**，
且默认 ``dry_run=True``：第一次接真实柜台时宁可只审计不下单。

闸门只做「结构性」判断（白名单、数量、金额、日内累计），**不做**行情合理性
判断（如偏离现价过远）——后者需要实时快照，放在调用方组合实现，避免闸门
隐式依赖网络造成的不确定性。
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import RiskConfig

logger = logging.getLogger(__name__)


@dataclass
class RiskVerdict:
    allowed: bool
    code: str = "ok"          # ok | dry_run | symbol_denied | qty_exceeded | value_exceeded | daily_cap
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"allowed": self.allowed, "code": self.code, "reason": self.reason}


@dataclass
class _DayState:
    date: str = ""
    used_value: float = 0.0
    orders: int = 0


class RiskGate:
    """单进程内共享的风控闸门（日内累计按自然日滚动）。"""

    def __init__(self, cfg: RiskConfig, state_path: Path | None = None) -> None:
        self.cfg = cfg
        self.state_path = state_path
        self._state = _DayState()
        self._load()

    # --- 持久化（进程重启后日内累计不丢） ---------------------------------

    def _load(self) -> None:
        if self.state_path is None or not self.state_path.exists():
            return
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            self._state = _DayState(
                date=str(raw.get("date", "")),
                used_value=float(raw.get("used_value", 0.0)),
                orders=int(raw.get("orders", 0)),
            )
        except Exception as exc:   # 状态文件损坏不应阻断交易启动
            logger.warning("风控状态读取失败，按空状态启动：%s", exc)

    def _save(self) -> None:
        if self.state_path is None:
            return
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(
                json.dumps({"date": self._state.date,
                            "used_value": self._state.used_value,
                            "orders": self._state.orders},
                           ensure_ascii=False, indent=2),
                encoding="utf-8")
        except Exception as exc:
            logger.warning("风控状态写入失败：%s", exc)

    def _roll_day(self) -> None:
        today = time.strftime("%Y-%m-%d")
        if self._state.date != today:
            self._state = _DayState(date=today)
            self._save()

    # --- 检查 ---------------------------------------------------------------

    def daily_used(self) -> float:
        self._roll_day()
        return self._state.used_value

    def daily_orders(self) -> int:
        self._roll_day()
        return self._state.orders

    def check(self, *, side: str, symbol: str, amount: int,
              price: float | None) -> RiskVerdict:
        """买入/卖出前的结构化校验。price 为 None（市价）时跳过金额类阈值。"""
        self._roll_day()

        if self.cfg.dry_run:
            return RiskVerdict(False, "dry_run",
                               "风控处于 dry_run（QD_RISK_DRY_RUN=1）：只审计不下单，"
                               "未向柜台提交任何委托")

        symbol = (symbol or "").strip()
        if self.cfg.allowed_symbols and symbol not in self.cfg.allowed_symbols:
            return RiskVerdict(False, "symbol_denied",
                               f"标的 {symbol} 不在白名单内（allowed_symbols="
                               f"{','.join(self.cfg.allowed_symbols)}）")

        if amount <= 0 or amount % 100 != 0:
            return RiskVerdict(False, "qty_exceeded",
                               f"委托数量 {amount} 非法：A 股必须为 100 的整数倍")

        if self.cfg.max_qty and amount > self.cfg.max_qty:
            return RiskVerdict(False, "qty_exceeded",
                               f"委托数量 {amount} 超过单笔上限 {self.cfg.max_qty}")

        notional = None if price is None else price * amount
        if notional is not None:
            if self.cfg.max_order_value and notional > self.cfg.max_order_value:
                return RiskVerdict(False, "value_exceeded",
                                   f"单笔金额 {notional:,.2f} 超过上限 "
                                   f"{self.cfg.max_order_value:,.2f}")
            if self.cfg.daily_cap and self._state.used_value + notional > self.cfg.daily_cap:
                return RiskVerdict(False, "daily_cap",
                                   f"日内累计将达 {self._state.used_value + notional:,.2f}，"
                                   f"超过日上限 {self.cfg.daily_cap:,.2f}")

        return RiskVerdict(True)

    def record(self, *, symbol: str, amount: int, price: float | None) -> None:
        """成交后记账（供日内额度使用）。dry_run 不记账——没有真实成交。"""
        if self.cfg.dry_run or price is None:
            return
        self._roll_day()
        self._state.used_value += price * amount
        self._state.orders += 1
        self._save()

    def summary(self) -> dict[str, Any]:
        return {
            "dry_run": self.cfg.dry_run,
            "allowed_symbols": list(self.cfg.allowed_symbols) or None,
            "max_order_value": self.cfg.max_order_value or None,
            "daily_cap": self.cfg.daily_cap or None,
            "max_qty": self.cfg.max_qty or None,
            "used_value": round(self.daily_used(), 2),
            "orders": self.daily_orders(),
        }
