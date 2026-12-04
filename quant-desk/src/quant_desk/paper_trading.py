"""模拟盘 Paper Trading（方案 4.5.6）。

回测→实盘之间唯一的桥梁。不真实下单，模拟成交撮合。
独立资金池，与真实账户隔离。

账户状态持久化在 ``<data_dir>/paper_account.json``：现金、持仓、成交记录、
已结算交易日都落盘，引擎重启后继续沿用，而不是每次冷启动重置回 100 万空仓。
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .trading_calendar import load_holidays
from .fees import FeeProfile, TradeFee

logger = logging.getLogger(__name__)

__all__ = ["PaperAccountBook", "PaperTradingAccount", "PaperPosition", "PaperTrade",
           "PaperCashFlow", "owner_key_for"]

# 资金流水保留上限：够追溯，又不让 JSON 账本无限膨胀
_MAX_CASH_FLOWS = 500


def _today_str() -> str:
    return datetime.now().date().isoformat()


def _parse_amount(value: Any) -> float | None:
    """入金/出金金额解析：非数字、NaN、inf 一律视为非法。"""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if amount != amount or amount in (float("inf"), float("-inf")):
        return None
    return amount


def _positive_price(value: Any) -> float | None:
    """下单价格解析：非数字、NaN、inf、0 与负数一律视为非法。"""
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if price != price or price in (float("inf"), float("-inf")) or price <= 0:
        return None
    return price


def _trading_days_since(start_iso: str, today: date | None = None,
                        holidays: Iterable[str] | None = None) -> int:
    """started_at 之后到今天（含今天）经过的交易日数。

    按周一~周五推算，并剔除已知节假日（``holidays`` 来自本地交易日历文件，
    见 ``trading_calendar.sync_holidays``）。没有节假日数据时就是纯周一~周五；
    宁可多算一天让门槛晚一点，也不因为缺日历把天数算少。

    历史缺陷：``trading_days`` 原先只由手动「收盘结算」按钮 +1，点 20 次就能凑满
    「模拟满 20 个交易日」的升级门槛。现在天数只由日历决定，按钮不再能改变它。
    """
    try:
        start = date.fromisoformat((start_iso or "")[:10])
    except ValueError:
        return 0
    end = today or datetime.now().date()
    if end <= start:
        return 0
    off_days = {str(item)[:10] for item in (holidays or ())}
    days = 0
    cursor = start
    while cursor < end:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5 and cursor.isoformat() not in off_days:
            days += 1
    return days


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
    # 累计买入费用（佣金 + 过户费）。avg_cost 仍是不含费用的成交均价（风控/展示沿用），
    # 卖出算已实现盈亏时按卖出比例摊销这部分，否则「现金只多了 280 元、pnl 却记
    # 307 元」——多出来的正是买入佣金。旧账本没有该字段时按 0 处理。
    buy_fees: float = 0.0


@dataclass
class PaperTrade:
    symbol: str
    side: str
    qty: int
    price: float
    value: float
    cost: float
    timestamp: str
    # 卖出时的已实现盈亏（扣除佣金与印花税后）；买入为 None。
    # 旧账本没有这个字段，「模拟胜率」据此判「判不了」，不拿 0 或恒真顶替。
    pnl: float | None = None
    # 费用拆分：旧账本只有 cost 合计，拆分字段默认 0；新成交会写全。
    commission: float = 0.0
    stamp_duty: float = 0.0
    transfer_fee: float = 0.0


@dataclass
class PaperCashFlow:
    """模拟盘资金流水：入金 / 出金 / 重置。"""
    timestamp: str
    kind: str
    amount: float
    cash_after: float
    note: str = ""


_POSITION_FIELDS = {f.name for f in fields(PaperPosition)}
_TRADE_FIELDS = {f.name for f in fields(PaperTrade)}
_FLOW_FIELDS = {f.name for f in fields(PaperCashFlow)}


def _restore_rows(cls: type, rows: Any, allowed: set[str]) -> list[Any]:
    """逐条还原账本行：只取当前 dataclass 认识的字段，坏行跳过而不是整本失败。

    账本会在版本之间增删字段：旧账本少字段用默认值，未知字段直接忽略；某一行
    类型不对只丢那一行，不会因为一条脏数据把全部持仓/成交按空仓重置。
    """
    out: list[Any] = []
    if not isinstance(rows, list):
        return out
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        kwargs = {k: v for k, v in raw.items() if k in allowed}
        try:
            out.append(cls(**kwargs))
        except (TypeError, ValueError):
            continue
    return out


@dataclass
class PaperTradingAccount:
    """模拟盘账户。独立资金池，模拟成交撮合。"""
    initial_cash: float = 1_000_000.0
    # None = 未显式指定，按 initial_cash 初始化；写成常量默认值会让
    # PaperTradingAccount(initial_cash=10_000) 的现金仍是 100 万（模拟盘盈亏基数错误）
    cash: float | None = None
    commission_rate: float = 0.0003
    stamp_duty_rate: float = 0.001
    transfer_fee_rate: float = 0.00001
    min_commission: float = 5.0
    positions: dict[str, PaperPosition] = field(default_factory=dict)
    trades: list[PaperTrade] = field(default_factory=list)
    cash_flows: list[PaperCashFlow] = field(default_factory=list)
    started_at: str = ""
    trading_days: int = 0
    # 已知节假日（来自交易日历文件）：用于把「模拟运行天数」算准，
    # 不属于账本本体，随数据目录共享，不写进 paper_account.json。
    holidays: set[str] = field(default_factory=set, repr=False, compare=False)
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
            self.holidays = load_holidays(self.storage_path.parent)
            # 启动即按日期滚动一次可用量：旧账本里 available=0 的跨日持仓
            # 不必等手动 settle 就能卖（并在文件中写回正确值）。
            self.refresh_availability()

    def fee_profile(self) -> FeeProfile:
        """账本自带的默认费率；运行实例有账户费率时由调用方传入覆盖。"""
        return FeeProfile(
            commission_rate=self.commission_rate,
            min_commission=self.min_commission,
            stamp_duty_rate=self.stamp_duty_rate,
            transfer_fee_rate=self.transfer_fee_rate,
        ).normalized()

    # --- 持久化 -------------------------------------------------------------

    def _load(self) -> None:
        """从 JSON 恢复现金 / 持仓 / 成交 / 交易日；损坏或缺文件则保持默认空仓。"""
        path = self.storage_path
        if path is None or not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("账本根节点不是 JSON 对象")
            self.cash = float(data.get("cash", self.initial_cash))
            self.initial_cash = float(data.get("initial_cash", self.initial_cash))
            self.trading_days = int(data.get("trading_days", 0))
            self.started_at = data.get("started_at") or self.started_at
            self.commission_rate = float(
                data.get("commission_rate", self.commission_rate))
            self.stamp_duty_rate = float(
                data.get("stamp_duty_rate", self.stamp_duty_rate))
            self.transfer_fee_rate = float(
                data.get("transfer_fee_rate", self.transfer_fee_rate))
            self.min_commission = float(
                data.get("min_commission", self.min_commission))
            self.positions = {}
            for sym, raw in (data.get("positions") or {}).items():
                if not isinstance(raw, dict):
                    continue
                kwargs = {k: v for k, v in raw.items() if k in _POSITION_FIELDS}
                kwargs.setdefault("symbol", str(sym))
                try:
                    self.positions[str(sym)] = PaperPosition(**kwargs)
                except (TypeError, ValueError):
                    continue
            self.trades = _restore_rows(PaperTrade, data.get("trades"), _TRADE_FIELDS)
            self.cash_flows = _restore_rows(
                PaperCashFlow, data.get("cash_flows"), _FLOW_FIELDS)
            # 日志里的资金只给量级（P8：金额脱敏）：精确值留在账本与对账里
            from .local.redact import mask_amount

            logger.info("模拟盘账户已从 %s 恢复：现金 %s，持仓 %d，成交 %d 笔",
                        path, mask_amount(self.cash), len(self.positions), len(self.trades))
        except Exception as exc:  # 账本损坏不能拖垮引擎启动
            # 读不懂的账本先改名留档再按空仓初始化：否则紧接着的 _save 会把
            # 原文件覆盖成空账本，用户的历史模拟记录连查都没法查。
            backup = path.with_name(
                f"{path.name}.broken-{datetime.now().strftime('%Y%m%d%H%M%S')}")
            try:
                path.replace(backup)
                logger.warning("模拟盘账本加载失败（%s），原文件已留档为 %s",
                               exc, backup.name)
            except OSError as move_err:
                logger.warning("模拟盘账本加载失败（%s），留档也失败（%s）",
                               exc, move_err)

    def _save(self) -> None:
        """把当前账户状态写回 JSON；写失败只记日志，不阻断下单流程。

        先写临时文件再 ``os.replace`` 原子替换：直接覆盖时进程在写入中途被杀会
        留下半截 JSON，下次启动按损坏处理，整本模拟持仓与成交就没了。
        """
        path = self.storage_path
        if path is None:
            return
        tmp: Path | None = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "initial_cash": self.initial_cash,
                "cash": self.cash,
                "trading_days": self.trading_days,
                "started_at": self.started_at,
                "commission_rate": self.commission_rate,
                "stamp_duty_rate": self.stamp_duty_rate,
                "transfer_fee_rate": self.transfer_fee_rate,
                "min_commission": self.min_commission,
                "positions": {s: asdict(p) for s, p in self.positions.items()},
                "trades": [asdict(t) for t in self.trades],
                "cash_flows": [asdict(f) for f in self.cash_flows],
            }
            tmp = path.with_name(f"{path.name}.tmp")
            tmp.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
        except Exception as exc:
            logger.warning("模拟盘账本保存失败：%s", exc)
            if tmp is not None:
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)

    def refresh_availability(self) -> None:
        """按交易日滚动 T+1 可用量（每天进入买/卖/查询前自动调用）。

        历史缺陷：``settle_day()`` 只挂在手动 ``POST /api/paper-trading/settle``，
        自动实例从不触发，导致持仓 ``available_qty`` 永久为 0，卖出/止损/强平全被
        「T+1：可用 0」拒绝。这里用「当日买入锁定数」做判据：交易日翻篇后 lock
        自动清零，可用量随之恢复为全额持仓。
        """
        today = _today_str()
        changed = False
        # 交易日按日历重算：账本放几天没开，天数照样往前走；手动按钮无法改变它
        days = _trading_days_since(self.started_at, holidays=self.holidays)
        if self.trading_days != days:
            self.trading_days = days
            changed = True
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

    def buy(self, symbol: str, qty: int, price: float,
            fee_profile: FeeProfile | None = None) -> dict[str, Any]:
        # 数量/价格必须为正：负数会让 total_cost 变负，绕过「资金不足」检查
        # 反而给账户加钱，并在账本里留下负持仓（实测 -100 股 → 现金 +995）。
        try:
            qty = int(qty)
        except (TypeError, ValueError):
            return {"ok": False, "reason": "买入数量必须是正整数"}
        if qty <= 0:
            return {"ok": False, "reason": "买入数量必须大于 0"}
        price = _positive_price(price)
        if price is None:
            return {"ok": False, "reason": "买入价格必须是大于 0 的有效数字"}
        self.refresh_availability()
        value = qty * price
        profile = (fee_profile or self.fee_profile()).normalized()
        fee = profile.compute(value, "buy")
        total_cost = value + fee.total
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
            pos.buy_fees = float(pos.buy_fees or 0) + fee.total
            pos.locked_qty = (int(pos.locked_qty or 0) + qty
                              if pos.last_buy_date == today else qty)
            pos.last_buy_date = today
            pos.available_qty = max(0, pos.qty - pos.locked_qty)
        else:
            self.positions[symbol] = PaperPosition(
                symbol=symbol, qty=qty, avg_cost=price, highest_price=price,
                opened_at=datetime.now().isoformat(timespec="seconds"),
                locked_qty=qty, last_buy_date=today, available_qty=0,
                buy_fees=fee.total)
        self.trades.append(PaperTrade(
            symbol, "buy", qty, price, value, fee.total,
            datetime.now().isoformat(timespec="seconds"),
            commission=fee.commission,
            stamp_duty=fee.stamp_duty,
            transfer_fee=fee.transfer_fee))
        self._save()
        return {"ok": True, "value": value, "price": price,
                "cost": fee.total, **fee.to_dict()}

    def sell(self, symbol: str, qty: int, price: float,
             fee_profile: FeeProfile | None = None) -> dict[str, Any]:
        # 与 buy 同理：sell(-50) 会走「可用量 0 < -50 为假」的检查，凭空加仓、
        # 并把现金扣掉一笔根本不存在的成交。
        try:
            qty = int(qty)
        except (TypeError, ValueError):
            return {"ok": False, "reason": "卖出数量必须是正整数"}
        if qty <= 0:
            return {"ok": False, "reason": "卖出数量必须大于 0"}
        price = _positive_price(price)
        if price is None:
            return {"ok": False, "reason": "卖出价格必须是大于 0 的有效数字"}
        self.refresh_availability()
        value = qty * price
        profile = (fee_profile or self.fee_profile()).normalized()
        fee = profile.compute(value, "sell")
        net = value - fee.total
        pos = self.positions.get(symbol)
        if not pos or pos.available_qty < qty:
            avail = pos.available_qty if pos else 0
            return {"ok": False, "reason": f"T+1：可用 {avail} < 卖出 {qty}"}
        # 已实现盈亏必须与现金变动一致：卖出净额 − 卖出成本 − 摊销到本笔的买入费用
        before_qty = pos.qty
        fee_alloc = (float(pos.buy_fees or 0) * qty / before_qty
                     if before_qty else 0.0)
        pos.qty -= qty
        pos.available_qty -= qty
        pos.buy_fees = max(0.0, float(pos.buy_fees or 0) - fee_alloc)
        self.cash += net
        realized = (price - pos.avg_cost) * qty - fee.total - fee_alloc
        if pos.qty <= 0:
            del self.positions[symbol]
        self.trades.append(PaperTrade(
            symbol, "sell", qty, price, value, fee.total,
            datetime.now().isoformat(timespec="seconds"),
            pnl=round(realized, 4),
            commission=fee.commission,
            stamp_duty=fee.stamp_duty,
            transfer_fee=fee.transfer_fee))
        self._save()
        return {"ok": True, "value": value, "price": price,
                "cost": fee.total, **fee.to_dict()}

    # --- 资金入口 / 出口 -----------------------------------------------------

    def deposit(self, amount: float, note: str = "") -> dict[str, Any]:
        """入金：现金与本金基数同步增加，收益率口径不被稀释。"""
        parsed = _parse_amount(amount)
        if parsed is None or parsed <= 0:
            return {"ok": False, "reason": "入金金额必须大于 0"}
        self.cash += parsed
        self.initial_cash += parsed
        self._record_cash_flow("deposit", parsed, note)
        self._save()
        return {"ok": True, "cash": round(self.cash, 2),
                "initial_cash": round(self.initial_cash, 2)}

    def withdraw(self, amount: float, note: str = "") -> dict[str, Any]:
        """出金：只能出可用现金，持仓市值不算（否则会出出现金为负、被迫强平）。"""
        parsed = _parse_amount(amount)
        if parsed is None or parsed <= 0:
            return {"ok": False, "reason": "出金金额必须大于 0"}
        if parsed > self.cash:
            return {"ok": False,
                    "reason": f"可出金 {self.cash:.2f} 元，不足 {parsed:.2f} 元"}
        self.cash -= parsed
        # 本金基数同步下调（出的是本金或已实现盈利都记作净入金减少），下限 0
        self.initial_cash = max(0.0, self.initial_cash - parsed)
        self._record_cash_flow("withdraw", parsed, note)
        self._save()
        return {"ok": True, "cash": round(self.cash, 2),
                "initial_cash": round(self.initial_cash, 2)}

    def reset(self, initial_cash: float = 1_000_000.0,
              note: str = "") -> dict[str, Any]:
        """重置模拟盘：清空持仓/成交/流水，按新本金重新开始。

        这是破坏性操作，调用方（UI）必须先二次确认。重置本身留一条流水，
        避免「账本突然变回 100 万」却查不到原因。
        """
        parsed = _parse_amount(initial_cash)
        if parsed is None or parsed <= 0:
            return {"ok": False, "reason": "初始资金必须大于 0"}
        self.initial_cash = parsed
        self.cash = parsed
        self.positions.clear()
        self.trades.clear()
        self.cash_flows.clear()
        self.trading_days = 0
        self.started_at = datetime.now().isoformat(timespec="seconds")
        self._record_cash_flow("reset", parsed, note)
        self._save()
        return {"ok": True, **self.summary()}

    def _record_cash_flow(self, kind: str, amount: float, note: str) -> None:
        self.cash_flows.append(PaperCashFlow(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            kind=kind, amount=round(amount, 2),
            cash_after=round(self.cash, 2), note=note or ""))
        if len(self.cash_flows) > _MAX_CASH_FLOWS:
            self.cash_flows = self.cash_flows[-_MAX_CASH_FLOWS:]

    def settle_day(self) -> None:
        """推进一个结算周期：解锁 T+1 可用量 + 按日历重算交易日。

        交易日不再由本方法 +1（原先手动点 20 次就能凑满「模拟满 20 个交易日」
        的升级门槛），而是按 ``started_at`` 到今天的交易日推算；本方法只负责
        T+1 解锁，供内部与测试模拟「跨日」。
        """
        today = _today_str()
        for pos in self.positions.values():
            pos.available_qty = pos.qty
            pos.locked_qty = 0
            # 标记「今天已完成结算、无当日锁定」，否则 refresh_availability 会
            # 按建仓日重新推断出当天锁定，把刚解锁的仓又锁回去。
            pos.last_buy_date = today
        self.trading_days = _trading_days_since(self.started_at,
                                                holidays=self.holidays)
        self._save()

    def sync_day(self) -> int:
        """即时刷新：按日历重算交易日 + 刷新 T+1 可用量。

        给「立即补结算」按钮用。与 ``settle_day`` 的区别：不强制解锁当日买入的
        仓位，避免手动点击绕过 T+1。
        """
        self.refresh_availability()
        return self.trading_days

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
        paper_win_rate: float | None = None
        if backtest_win_rate > 0:
            # 历史缺陷：这里用「sell 且 value > 0」计胜，而任何卖出的 value 恒为正，
            # 于是模拟胜率永远 100%、这一条永远放行。现在按每笔卖出的**已实现盈亏**
            # 判定；老账本没有 pnl 就明说「判不了」，既不补 0 也不当作达标。
            sells = [t for t in self.trades if t.side == "sell"]
            judged = [t for t in sells if t.pnl is not None]
            if not sells:
                blockers.append("无卖出记录，模拟胜率判不了")
            elif not judged:
                blockers.append("卖出记录缺少逐笔盈亏（旧账本），模拟胜率判不了")
            else:
                wins = sum(1 for t in judged if (t.pnl or 0) > 0)
                paper_win_rate = wins / len(judged)
                if paper_win_rate < backtest_win_rate * 0.8:
                    blockers.append(
                        f"模拟胜率 {paper_win_rate*100:.1f}% < "
                        f"回测 {backtest_win_rate*80:.1f}%")
        return {
            "can_go_live": not blockers,
            "trading_days": self.trading_days,
            "min_days": min_days,
            "paper_win_rate": (round(paper_win_rate * 100, 2)
                               if paper_win_rate is not None else None),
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
            "fee_profile": self.fee_profile().to_dict(),
            # 最近 50 条资金流水（新→旧）：让「现金为什么变了」可追溯
            "cash_flows": [asdict(f) for f in self.cash_flows[-50:]][::-1],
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
