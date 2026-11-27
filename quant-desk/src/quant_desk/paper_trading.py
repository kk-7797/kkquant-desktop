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

__all__ = ["PaperAccountBook", "PaperTradingAccount", "PaperPosition", "PaperTrade",
           "owner_key_for"]


def _today_str() -> str:
    return datetime.now().date().isoformat()


def owner_key_for(owner_scope: str, owner_id: str = "") -> str:
    """归属 → 账本文件 key。

    存储值沿用 GUEST / PERSON（见 ``local/scope.py``）；GUEST（含单机模式）沿用
    历史文件 ``paper_account.json``，个人账号各用 ``paper_account_person_<id>.json``。
    没有账号归属的请求一律落到 GUEST，不会看到别人的模拟持仓。
    """
    scope = (owner_scope or "").strip().upper()
    if scope == "PERSON" and str(owner_id or "").strip():
        safe = "".join(ch for ch in str(owner_id).strip() if ch.isalnum() or ch in "-_")
        return f"person-{safe}"
    return "GUEST"


@dataclass
class PaperPosition:
    symbol: str
    qty: int
    avg_cost: float
    available_qty: int = 0
    # 建仓时间与持有期最高价：系统级风控的「持仓超时 / 移动止损」要用
    opened_at: str = ""
    highest_price: float = 0.0
    # T+1 锁定：当日买入的数量。只有交易日翻篇后 lock 才清零，
    # 否则可用量永远停在建仓日算出来的 0（历史缺陷：settle 只在手动接口里调）。
    locked_qty: int = 0
    last_buy_date: str = ""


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
            # 启动即按日期滚动一次可用量：旧账本里 available=0 的跨日持仓
            # 不必等手动 settle 就能卖（并在文件中写回正确值）。
            self.refresh_availability()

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

    def refresh_availability(self) -> None:
        """按交易日滚动 T+1 可用量（每天进入买/卖/查询前自动调用）。

        历史缺陷：``settle_day()`` 只挂在手动 ``POST /api/paper-trading/settle``，
        自动实例从不触发，导致持仓 ``available_qty`` 永久为 0，卖出/止损/强平全被
        「T+1：可用 0」拒绝。这里用「当日买入锁定数」做判据：交易日翻篇后 lock
        自动清零，可用量随之恢复为全额持仓。
        """
        today = _today_str()
        changed = False
        for pos in self.positions.values():
            # 旧账本没有 last_buy_date：按建仓日推断当日锁定，避免把当天建的仓
            # 直接放成可卖（跨天持仓则全部解锁）。推断完写回 last_buy_date，
            # 后续走正常的「当日锁定数」逻辑。
            if not pos.last_buy_date:
                opened_day = (pos.opened_at or "")[:10]
                if opened_day:
                    pos.last_buy_date = opened_day
                    pos.locked_qty = (int(pos.qty) if opened_day >= today else 0)
                    changed = True
            if pos.last_buy_date != today and pos.locked_qty:
                pos.locked_qty = 0
                changed = True
            avail = max(0, int(pos.qty) - int(pos.locked_qty or 0))
            if pos.available_qty != avail:
                pos.available_qty = avail
                changed = True
        if changed:
            self._save()

    def buy(self, symbol: str, qty: int, price: float) -> dict[str, Any]:
        self.refresh_availability()
        value = qty * price
        commission = max(value * self.commission_rate, 5.0)
        total_cost = value + commission
        if total_cost > self.cash:
            return {"ok": False, "reason": f"资金不足：需要 {total_cost:.0f} > 可用 {self.cash:.0f}"}
        self.cash -= total_cost
        today = _today_str()
        pos = self.positions.get(symbol)
        if pos:
            new_qty = pos.qty + qty
            pos.avg_cost = (pos.avg_cost * pos.qty + value) / new_qty
            pos.qty = new_qty
            pos.highest_price = max(pos.highest_price, price)
            pos.locked_qty = (int(pos.locked_qty or 0) + qty
                              if pos.last_buy_date == today else qty)
            pos.last_buy_date = today
            pos.available_qty = max(0, pos.qty - pos.locked_qty)
        else:
            self.positions[symbol] = PaperPosition(
                symbol=symbol, qty=qty, avg_cost=price, highest_price=price,
                opened_at=datetime.now().isoformat(timespec="seconds"),
                locked_qty=qty, last_buy_date=today, available_qty=0)
        self.trades.append(PaperTrade(symbol, "buy", qty, price, value, commission,
                                      datetime.now().isoformat(timespec="seconds")))
        self._save()
        return {"ok": True, "value": value, "commission": commission}

    def sell(self, symbol: str, qty: int, price: float) -> dict[str, Any]:
        self.refresh_availability()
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
        today = _today_str()
        for pos in self.positions.values():
            pos.available_qty = pos.qty
            pos.locked_qty = 0
            # 标记「今天已完成结算、无当日锁定」，否则 refresh_availability 会
            # 按建仓日重新推断出当天锁定，把刚解锁的仓又锁回去。
            pos.last_buy_date = today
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
        # 查询前先按自然日滚动可用量：历史持仓（available=0）也能立刻卖
        self.refresh_availability()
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


class PaperAccountBook:
    """按归属拆分的模拟盘账本集合（一个归属一本账）。

    历史缺陷：整机只有一本 ``paper_account.json``，在线账号（PERSON）查模拟盘
    会看到游客/单机账本的持仓与现金（「0 实例 0 信号 + 9 只持仓 43.68 万」）。
    现在按 ``owner_key_for`` 分配文件：GUEST 沿用旧文件保持向后兼容，
    个人账号各一本独立账本、互不可见。
    """

    def __init__(self, data_dir: Path | str, *,
                 initial_cash: float = 1_000_000.0) -> None:
        self.data_dir = Path(data_dir)
        self.initial_cash = initial_cash
        self._accounts: dict[str, PaperTradingAccount] = {}

    def path_for(self, key: str) -> Path:
        if key == "GUEST":
            return self.data_dir / "paper_account.json"
        return self.data_dir / f"paper_account_{key.lower()}.json"

    def get(self, owner_scope: str = "GUEST", owner_id: str = "") -> PaperTradingAccount:
        key = owner_key_for(owner_scope, owner_id)
        acct = self._accounts.get(key)
        if acct is None:
            acct = PaperTradingAccount(
                initial_cash=self.initial_cash, storage_path=self.path_for(key))
            self._accounts[key] = acct
        return acct

    @property
    def default(self) -> PaperTradingAccount:
        """单机/游客账本（旧 ``paper_account.json``，兼容历史数据与风控）。"""
        return self.get("GUEST", "")

    def keys(self) -> list[str]:
        return sorted(self._accounts)