"""模拟盘 Paper Trading（方案 4.5.6）。

回测→实盘之间唯一的桥梁。不真实下单，模拟成交撮合。
独立资金池，与真实账户隔离。

账户状态持久化在 ``<data_dir>/paper_account.json``：现金、持仓、成交记录、
已结算交易日都落盘，引擎重启后继续沿用，而不是每次冷启动重置回 100 万空仓。
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["PaperTradingAccount", "PaperPosition", "PaperTrade"]


@dataclass
class PaperPosition:
    symbol: str
    qty: int
    avg_cost: float
    available_qty: int = 0
    # 建仓时间与持有期最高价：系统级风控的「持仓超时 / 移动止损」要用
    opened_at: str = ""
    highest_price: float = 0.0


@dataclass
class PaperTrade:
    symbol: str
    side: str
    qty: int
    price: float
    value: float
    cost: float
    timestamp: str


@dataclass
class PaperTradingAccount:
    """模拟盘账户。独立资金池，模拟成交撮合。"""
    initial_cash: float = 1_000_000.0
    # None = 未显式指定，按 initial_cash 初始化；写成常量默认值会让
    # PaperTradingAccount(initial_cash=10_000) 的现金仍是 100 万（模拟盘盈亏基数错误）
    cash: float | None = None
    commission_rate: float = 0.0003
    stamp_duty_rate: float = 0.001
    positions: dict[str, PaperPosition] = field(default_factory=dict)
    trades: list[PaperTrade] = field(default_factory=list)
    started_at: str = ""
    trading_days: int = 0
    # 持久化路径；为 None 时不落盘（仅内存，便于单测与临时账户）
    storage_path: Path | str | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.cash is None:
            self.cash = self.initial_cash
        if not self.started_at:
            self.started_at = datetime.now().isoformat(timespec="seconds")
        if self.storage_path is not None:
            self.storage_path = Path(self.storage_path)
            self._load()

    # --- 持久化 -------------------------------------------------------------

    def _load(self) -> None:
        """从 JSON 恢复现金 / 持仓 / 成交 / 交易日；损坏或缺文件则保持默认空仓。"""
        path = self.storage_path
        if path is None or not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.cash = float(data.get("cash", self.initial_cash))
            self.initial_cash = float(data.get("initial_cash", self.initial_cash))
            self.trading_days = int(data.get("trading_days", 0))
            self.started_at = data.get("started_at") or self.started_at
            self.positions = {
                sym: PaperPosition(**pos)
                for sym, pos in data.get("positions", {}).items()
            }
            self.trades = [PaperTrade(**t) for t in data.get("trades", [])]
            # 日志里的资金只给量级（P8：金额脱敏）：精确值留在账本与对账里
            from .local.redact import mask_amount

            logger.info("模拟盘账户已从 %s 恢复：现金 %s，持仓 %d，成交 %d 笔",
                        path, mask_amount(self.cash), len(self.positions), len(self.trades))
        except Exception as exc:  # 账本损坏不能拖垮引擎启动
            logger.warning("模拟盘账本加载失败，按空仓初始化：%s", exc)

    def _save(self) -> None:
        """把当前账户状态写回 JSON；写失败只记日志，不阻断下单流程。"""
        path = self.storage_path
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "initial_cash": self.initial_cash,
                "cash": self.cash,
                "trading_days": self.trading_days,
                "started_at": self.started_at,
                "positions": {s: asdict(p) for s, p in self.positions.items()},
                "trades": [asdict(t) for t in self.trades],
            }
            path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("模拟盘账本保存失败：%s", exc)

    def buy(self, symbol: str, qty: int, price: float) -> dict[str, Any]:
        value = qty * price
        commission = max(value * self.commission_rate, 5.0)
        total_cost = value + commission
        if total_cost > self.cash:
            return {"ok": False, "reason": f"资金不足：需要 {total_cost:.0f} > 可用 {self.cash:.0f}"}
        self.cash -= total_cost
        pos = self.positions.get(symbol)
        if pos:
            new_qty = pos.qty + qty
            pos.avg_cost = (pos.avg_cost * pos.qty + value) / new_qty
            pos.qty = new_qty
            pos.highest_price = max(pos.highest_price, price)
        else:
            self.positions[symbol] = PaperPosition(
                symbol=symbol, qty=qty, avg_cost=price, highest_price=price,
                opened_at=datetime.now().isoformat(timespec="seconds"))
        self.trades.append(PaperTrade(symbol, "buy", qty, price, value, commission,
                                      datetime.now().isoformat(timespec="seconds")))
        self._save()
        return {"ok": True, "value": value, "commission": commission}

    def sell(self, symbol: str, qty: int, price: float) -> dict[str, Any]:
        value = qty * price
        commission = max(value * self.commission_rate, 5.0)
        stamp = value * self.stamp_duty_rate
        net = value - commission - stamp
        pos = self.positions.get(symbol)
        if not pos or pos.available_qty < qty:
            avail = pos.available_qty if pos else 0
            return {"ok": False, "reason": f"T+1：可用 {avail} < 卖出 {qty}"}
        pos.qty -= qty
        pos.available_qty -= qty
        self.cash += net
        if pos.qty <= 0:
            del self.positions[symbol]
        self.trades.append(PaperTrade(symbol, "sell", qty, price, value,
                                      commission + stamp,
                                      datetime.now().isoformat(timespec="seconds")))
        self._save()
        return {"ok": True, "value": value, "cost": commission + stamp}

    def settle_day(self) -> None:
        """每日结算：T+1 可用量刷新 + 交易日+1。"""
        for pos in self.positions.values():
            pos.available_qty = pos.qty
        self.trading_days += 1
        self._save()

    def total_asset(self, prices: dict[str, float]) -> float:
        return self.cash + sum(
            p.qty * prices.get(p.symbol, p.avg_cost) for p in self.positions.values())

    def can_go_live(self, *, min_days: int = 20,
                    max_drawdown: float = 0.15,
                    backtest_win_rate: float = 0.0) -> dict[str, Any]:
        """检查是否满足模拟盘→实盘的转场条件（方案 4.5.6）。"""
        blockers: list[str] = []
        if self.trading_days < min_days:
            blockers.append(f"模拟运行 {self.trading_days} 天，需 ≥ {min_days} 天")
        if not self.trades:
            blockers.append("无交易记录")
        if backtest_win_rate > 0:
            wins = sum(1 for t in self.trades if t.side == "sell" and t.value > 0)
            sells = sum(1 for t in self.trades if t.side == "sell")
            if sells > 0:
                paper_win_rate = wins / sells
                if paper_win_rate < backtest_win_rate * 0.8:
                    blockers.append(f"模拟胜率 {paper_win_rate*100:.1f}% < 回测 {backtest_win_rate*80:.1f}%")
        return {
            "can_go_live": not blockers,
            "trading_days": self.trading_days,
            "min_days": min_days,
            "blockers": blockers,
        }

    def summary(self) -> dict[str, Any]:
        return {
            "initial_cash": self.initial_cash,
            "cash": round(self.cash, 2),
            "positions": {s: {"qty": p.qty, "avg_cost": p.avg_cost,
                              "available": p.available_qty,
                              "opened_at": p.opened_at,
                              "highest_price": p.highest_price}
                          for s, p in self.positions.items()},
            "trades": len(self.trades),
            "trading_days": self.trading_days,
            "started_at": self.started_at,
        }