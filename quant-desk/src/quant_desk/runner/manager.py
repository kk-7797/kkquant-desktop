"""策略运行管理器：单机模式「运行策略」的引擎侧核心。

一个 Run = 一个 asyncio 任务，交易时段内按固定间隔：
拉 K 线 → 推给常驻策略实例（只处理新增 bar，同 bar 捕获买卖意图）
→ 风控前置（A 股规则 / 主动止损止盈 / 策略级额度）→ 执行
（sim=模拟盘账本 / live= KKTrade 本机网关（兼容码 fqgate），fail-closed）。

实盘通道白名单：仅 fqgate（兼容码，实际指向 KKTrade 本机网关 :17800）；
guling 自 2.0.1 起停用，不再接受实盘运行。
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta
from datetime import time as dt_time
from typing import Any

from ..advice import StrategySignalCreate
from ..backtest.engine import BacktestUnavailable
from ..clients.hours import current_holidays
from ..clients.market import MarketService, MarketUnavailable
from ..contracts.runner import LIVE_CHANNELS
from ..data.bundle import build_bundle
from ..data.delivery import DerivedCoverageError, attach_derived
from ..data.manifest import MAX_RUNTIME_BARS, runtime_unsupported
from ..monitor.engine import is_trading_hours
from ..paper_trading import PaperAccountBook, PaperTradingAccount, owner_key_for
from ..risk.exit_rules import ExitRule, evaluate_rule
from ..strategy.loader import make_strategy_factory
from ..strategy.service import StrategyService, StrategyStateError
from ..strategy_risk import StrategyRiskConfig, StrategyRiskGate
from ..trading.channel_registry import ChannelRegistry
from .ports import LocalRunPorts, brief_run
from .probe import (
    CrossSectionRuntime,
    SignalProbeError,
    StrategyRuntime,
    TradeIntent,
)
from .store import RunInstance, RunStore

__all__ = ["RunManager", "LIVE_CHANNELS"]

logger = logging.getLogger(__name__)

# 非交易时段的休眠间隔（秒）——到点后只做轻量判断，不拉行情
_OFFLINE_SLEEP_SECS = 120
# 预热 K 线根数：覆盖常见指标最长周期（60/120），留足预热
_WINDOW_BARS = 200
# 实盘委托超过该时长仍查不到成交/活动记录，标记 expired 并提示人工核对
_ORDER_STALE_SECS = 900
# 自动选股：每日开盘后扫全 A，取成交额前 N 作为候选池（再按策略买入信号筛选）
_AUTO_UNIVERSE_TOP_N = 50
_AUTO_UNIVERSE_MAX_ITEMS = 6000
_AUTO_SCAN_START = dt_time(9, 32)
_AUTO_SCAN_RETRY_SECS = 300
# 策略实例的最小注入现金：backtrader 用 0 现金会除零（SignalProbeError → 实例失效）。
# 只影响实例内部记账，真实下单仍受 run 剩余本金与纸面现金双重约束。
_MIN_RUNTIME_CASH = 1_000.0


def _split_symbol(symbol: str) -> tuple[str, str] | None:
    """标的统一写法 → (market, code)。与 app._split_symbol 同规则。"""
    s = (symbol or "").strip().upper()
    if len(s) > 6 and s[:4] in ("USHA", "USZA", "USHB", "USZB"):
        return s[:4], s[4:]
    if s.isdigit() and len(s) == 6:
        return ("USHA" if s[0] in ("5", "6", "9") else "USZA"), s
    return None


def _row_text(row: dict) -> str:
    try:
        return json.dumps(row, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(row)


def _digits(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(abs(value))
    if isinstance(value, str):
        cleaned = "".join(ch for ch in value if ch.isdigit())
        if cleaned:
            return int(cleaned)
    return None


_FILL_QTY_KEYS = ("成交数量", "成交量", "成交股数", "filledQty",
                  "filled_qty", "filledAmount", "dealQty", "dealAmount")
_WEAK_QTY_KEYS = ("amount", "qty", "数量")
_FILL_PRICE_KEYS = ("成交均价", "成交价格", "filledPrice", "avgPrice",
                    "dealPrice", "price")
_REJECT_WORDS = ("废单", "已撤", "拒绝", "REJECTED", "CANCEL")


def _looks_filled(text: str) -> bool:
    return any(word in text for word in
               ("全部成交", "已成", "FILLED", "filled", "部成", "部分成交"))


def _extract_filled_qty(row: dict) -> int:
    for key in _FILL_QTY_KEYS:
        if key in row:
            qty = _digits(row[key])
            if qty is not None:
                return qty
    # amount/qty 在部分网关里是委托数量，只有明确“已成交”时才采用
    if _looks_filled(_row_text(row)):
        for key in _WEAK_QTY_KEYS:
            if key in row:
                qty = _digits(row[key])
                if qty is not None:
                    return qty
    return 0


def _extract_fill_price(row: dict) -> float:
    for key in _FILL_PRICE_KEYS:
        if key in row:
            try:
                price = float(row[key])
            except (TypeError, ValueError):
                continue
            if price > 0:
                return price
    return 0.0


def _rows_rejected(rows: list[dict]) -> bool:
    return any(any(word in _row_text(row) for word in _REJECT_WORDS)
               for row in rows)


def _fill_info(rows: list[dict], order: dict) -> tuple[str, int, float]:
    total = 0
    price = 0.0
    rejected = False
    for row in rows:
        text = _row_text(row)
        total = max(total, _extract_filled_qty(row))
        price = _extract_fill_price(row) or price
        if any(word in text for word in _REJECT_WORDS):
            rejected = True
        if total <= 0 and any(word in text for word in
                              ("全部成交", "已成", "FILLED")):
            total = int(order["qty"])
    if total >= int(order["qty"]):
        status = "filled"
    elif total > 0:
        status = "partial"
    elif rejected:
        status = "rejected"
    else:
        status = "submitted"
    return status, total, price or float(order["price"])


def _age_seconds(created_at: Any) -> float | None:
    try:
        created = datetime.fromisoformat(str(created_at))
    except (TypeError, ValueError):
        return None
    return max(0.0, (datetime.now() - created).total_seconds())


def _next_session_start(now: datetime,
                        holidays: frozenset[str] | None = None) -> datetime | None:
    """下一个 A 股交易时段开始时间（跳过周末与节假日）。"""
    pool = current_holidays() if holidays is None else holidays
    for offset in range(0, 12):
        day = (now + timedelta(days=offset)).date()
        if day.weekday() >= 5 or day.isoformat() in pool:
            continue
        for hour, minute in ((9, 30), (13, 0)):
            start = datetime.combine(day, dt_time(hour, minute))
            if start > now:
                return start
    return None


def _current_phase(now: datetime) -> tuple[str, str]:
    if is_trading_hours(now):
        return "trading", ""
    nxt = _next_session_start(now)
    return "waiting_open", (nxt.isoformat(timespec="minutes") if nxt else "")


def _lot_size(cash: float, price: float, ratio: float = 0.95) -> int:
    """A 股整百股下单数量。"""
    if price <= 0 or cash <= 0:
        return 0
    return int(cash * ratio / price // 100 * 100)


def _desired_qty(intent: TradeIntent, max_qty: int) -> int:
    """策略显式数量优先，但不得超过资金允许上限，并保持整百。"""
    qty = max_qty
    if intent.size is not None and intent.size > 0:
        qty = min(int(intent.size), max_qty)
    return max(0, int(qty) // 100 * 100)


def _desired_sell_qty(intent: TradeIntent, held: int) -> int:
    """卖出允许零股（清仓场景），只需不超过实际持仓。"""
    if intent.size is not None and intent.size > 0:
        return max(0, min(int(intent.size), int(held)))
    return max(0, int(held))


def _disabled_risk_config() -> StrategyRiskConfig:
    """策略未配置 risk 参数时，闸门保持放行（不改变老行为）。"""
    return StrategyRiskConfig(
        max_daily_value=0.0, max_positions=0, max_position_pct=0.0,
        signal_cooldown_secs=0, stop_loss_threshold=0,
        max_signals_per_day=0)


def _risk_config_from_params(params: Any) -> StrategyRiskConfig:
    raw = params.get("risk") if isinstance(params, dict) else None
    if not isinstance(raw, dict) or not raw:
        return _disabled_risk_config()
    return StrategyRiskConfig(
        max_daily_value=_to_float(raw.get("max_daily_value")),
        max_positions=int(_to_float(raw.get("max_positions"))),
        max_position_pct=_to_float(raw.get("max_position_pct", 0.30)),
        signal_cooldown_secs=int(_to_float(raw.get("signal_cooldown_secs"))),
        stop_loss_threshold=int(_to_float(raw.get("stop_loss_threshold", 3))),
        max_signals_per_day=int(_to_float(raw.get("max_signals_per_day"))),
    )


def _risk_config_from_dict(raw: Any) -> StrategyRiskConfig:
    if not isinstance(raw, dict) or not raw:
        return _disabled_risk_config()
    return StrategyRiskConfig(
        max_daily_value=_to_float(raw.get("max_daily_value")),
        max_positions=int(_to_float(raw.get("max_positions"))),
        max_position_pct=_to_float(raw.get("max_position_pct")),
        signal_cooldown_secs=int(_to_float(raw.get("signal_cooldown_secs"))),
        stop_loss_threshold=int(_to_float(raw.get("stop_loss_threshold"))),
        max_signals_per_day=int(_to_float(raw.get("max_signals_per_day"))),
    )


def _gate_state(config: StrategyRiskConfig,
                gate: StrategyRiskGate) -> dict[str, Any]:
    return {"config": asdict(config), "state": gate.to_state()}


def _holding_minutes(opened_at: str) -> float | None:
    if not opened_at:
        return None
    try:
        opened = datetime.fromisoformat(str(opened_at))
    except (TypeError, ValueError):
        return None
    return max(0.0, (datetime.now() - opened).total_seconds() / 60.0)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


class RunManager:
    """策略运行实例的启停与 tick 执行。"""

    def __init__(self, store: RunStore, strategy_service: StrategyService,
                 market: MarketService, paper_account: PaperTradingAccount,
                 fqgate_trade: Any, trader: Any,
                 registry: ChannelRegistry,
                 rewards: Any = None,
                 trading_rules: Any = None,
                 risk_control: Any = None,
                 advice: Any = None,
                 paper_book: PaperAccountBook | None = None,
                 data_store: Any = None,
                 accounts: Any = None,
                 bridge: Any = None) -> None:
        self.store = store
        self.strategy_service = strategy_service
        self.market = market
        self.paper = paper_account
        # 按归属拆账本：每个 run 只认自己那本账（GUEST 沿用旧文件）
        self.paper_book = paper_book
        self.fqgate_trade = fqgate_trade
        self.trader = trader
        self.registry = registry
        self.rewards = rewards
        self.trading_rules = trading_rules
        self.risk_control = risk_control
        self.advice = advice
        self.data_store = data_store
        self.accounts = accounts
        # 引擎面（S3 / B4）：None = 本进程执行 I/O；http 模式下由内核桥接交给客户端
        self._bridge = bridge
        self._ports = LocalRunPorts(self)
        self._tasks: dict[str, asyncio.Task] = {}
        # run_id → (phase, next_open_at)，避免非交易时段每轮重复写库/落事件
        self._phases: dict[str, tuple[str, str]] = {}
        # (run_id, symbol) → 常驻策略实例
        self._runtimes: dict[tuple[str, str], StrategyRuntime] = {}
        # run_id → 策略级风控闸门（状态随 run 持久化）
        self._risk_gates: dict[str, StrategyRiskGate] = {}
        # 自动选股：每日只扫一次；目录/成交额榜按日缓存，多个实例共享
        self._auto_scan_lock = asyncio.Lock()
        self._auto_scan_day: dict[str, str] = {}
        self._auto_scan_retry_at: dict[str, datetime] = {}
        self._auto_note: dict[str, str] = {}
        self._universe_day = ""
        self._universe_top: list[dict[str, Any]] = []
        # 简称缓存：ST 的涨跌停宽度只能靠名字判，日线里没有名字。
        # 进程内缓存即可——一只票一天里改名的概率远低于查一次快照的代价。
        self._names: dict[str, str] = {}

    # --- 引擎面 I/O（S3 / B4）-------------------------------------------------

    async def _io(self, op: str, payload: dict[str, Any] | None = None) -> Any:
        """一个 I/O 动作：本进程直接执行；http 模式交给客户端代理。

        状态与判定都留在本类，这里只把「取数 / 下单 / 记模拟盘成交」交出去。
        """
        if self._bridge is None:
            return await self._ports.call(op, payload)
        return await self._bridge.request(op, dict(payload or {}))

    async def _pause(self, secs: float) -> None:
        """引擎节拍：http 模式下由客户端睡眠后再唤醒，内核不空转。"""
        if self._bridge is None:
            await asyncio.sleep(secs)
            return
        await self._bridge.request("sleep", {"secs": float(secs)})

    async def _paper_state(self, run: RunInstance) -> dict[str, Any]:
        """模拟盘快照（现金 + 持仓），跨进程后持仓是普通字典。"""
        data = await self._io("paper", {"run": brief_run(run)})
        return dict(data or {})

    # --- 生命周期 -------------------------------------------------------------

    async def recover(self) -> int:
        """引擎重启后恢复 running 状态的运行实例。返回恢复数量。

        实盘实例恢复前要再验许可：否则"到期后重启引擎"就成了绕过口子。
        """
        from ..licensing import live_allowed

        recovered = 0
        for run in self.store.list(status="running"):
            if run.mode == "live":
                allowed, why = live_allowed()
                if not allowed:
                    logger.warning("实盘实例 %s 未恢复：%s", run.id, why)
                    self.store.update_status(run.id, "error", f"许可不足，实盘实例未恢复：{why}")
                    continue
            try:
                self._launch(run)
                recovered += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("运行实例 %s 恢复失败：%s", run.id, exc)
                self.store.update_status(run.id, "error",
                                         f"引擎重启后恢复失败：{exc}")
        if recovered:
            logger.info("已恢复 %d 个策略运行实例", recovered)
        return recovered

    def shutdown(self) -> None:
        """进程退出前取消所有 tick 任务；状态保持 running，等下次启动恢复。"""
        for task in self._tasks.values():
            # 事件循环已关闭（进程退出/测试收尾场景）
            with contextlib.suppress(RuntimeError):
                task.cancel()
        self._tasks.clear()
        for runtime in list(self._runtimes.values()):
            runtime.stop()
        self._runtimes.clear()
        self._risk_gates.clear()

    # --- 对外操作 -------------------------------------------------------------

    async def start_run(self, *, strategy_id: str, mode: str,
                        channel: str = "", symbols: list[str],
                        capital: float = 100_000.0,
                        tick_interval: int = 60,
                        owner_scope: str = "GUEST",
                        owner_id: str = "",
                        account_slot: int = 0) -> RunInstance:
        """启动一个策略运行实例；任何前置不满足都抛 ValueError（fail-closed）。"""
        strategy = await self.strategy_service.get(strategy_id)
        if strategy is None:
            raise ValueError(f"策略 {strategy_id} 不存在")
        # 发布闸门：只有「已发布」的策略能启动。
        # 草稿只做了生成、还没走校验/发布；已停止的策略要先重新发布。前端启动下拉
        # 已按状态禁用，但 API 才是唯一可信边界——直接 POST 一个草稿 id 就能绕过
        # 发布闸门，被 `_sync_strategy_status` 悄悄抬成 simulating/live（P2 实测）。
        if strategy.status == "draft":
            raise ValueError(
                f"策略「{strategy.name}」还是草稿（未发布）：先在「策略开发」完成发布后再启动")
        if strategy.status == "stopped":
            raise ValueError(
                f"策略「{strategy.name}」已停止：先在「策略开发」重新发布后再启动")
        if mode not in ("sim", "live"):
            raise ValueError("运行模式只支持 sim（模拟）或 live（实盘）")
        clean_symbols = self._normalize_symbols(symbols)
        symbols_source = "user"
        if not clean_symbols:
            # 留空 = 自动选股。**不再回退到策略自带标的**：
            # 策略自带标的由前端启动弹窗预填（用户看得见、可改），一旦用户把它清空，
            # 就应当按"自动选股"跑，而不是又被引擎悄悄改回 600519。
            # 每日开盘扫全 A 成交额前 50，再用策略买入信号筛选。
            symbols_source = "auto"
        bad = [s for s in clean_symbols if _split_symbol(s) is None]
        if bad:
            raise ValueError(
                f"无效标的代码：{', '.join(bad)}（示例：600000 或 USHA600000）")
        manifest = strategy.data_requirements or {}
        universe = manifest.get("universe") or {}
        sector_pool = ""
        if not clean_symbols and str(universe.get("kind") or "") == "sector":
            # 板块标的池：只读本地已落库的成分快照，启动时不打外部接口。
            board = str(universe.get("sector") or "").strip().upper()
            limit = int(universe.get("limit") or 50)
            members = (self.data_store.sector_symbols(board, limit=limit)
                       if self.data_store is not None else [])
            if not members:
                raise ValueError(
                    f"板块 {board or '（未填）'} 还没有成分数据：先到「设置 → 数据能力」"
                    "打开公共研究源并抓一次该板块，再启动"
                    "（板块成分只有当日快照，引擎不会在启动时临时出网）")
            clean_symbols = self._normalize_symbols(members)
            symbols_source = "sector"
            sector_pool = board
        if manifest.get("crossSection"):
            unique = {_split_symbol(s) for s in clean_symbols
                      if _split_symbol(s) is not None}
            if len(unique) == 1:
                raise ValueError(
                    "横截面策略至少需要 2 个标的：请在启动时填写标的池，或留空走自动选股")
            if len(unique) > 50:
                raise ValueError("横截面策略单次最多 50 个标的，请缩减标的池后再启动")

        if mode == "live":
            channel = (channel or "").strip().lower()
            if channel not in LIVE_CHANNELS:
                raise ValueError(
                    "实盘通道只支持 KKTrade 本机网关（channel=fqgate）"
                    f"（当前：{channel or '未选择'}）")
            gate = await self.channel_readiness(channel)
            if not gate["ready"]:
                raise ValueError(f"通道 {channel} 未就绪：{gate['reason']}")
            # 实盘资金以券商端为准：FQGate 走 /v2/trade/summary 的 availableAmount，
            # 手填 capital 只当模拟盘用。读不到就 fail-closed——否则拿"10 万默认额度"
            # 去算下单量，真实可用只有几百块时会连续被券商拒单。
            synced_cash, funds_source = await self._live_funds(channel)
            if synced_cash is None:
                # 两个实盘通道都 fail-closed：读不到真实可用资金就不允许启动，
                # 否则会拿默认/手填额度去算下单量，真实可用不足时连续被柜台拒单。
                if channel == "fqgate":
                    raise ValueError(
                        f"读不到券商可用资金（{funds_source}）：先在 FQGate 完成交易端登录并刷新资金后重试")
                raise ValueError(
                    f"读不到受控端可用资金（{funds_source}）：先在 guling-trader 受控端登录并刷新资金后重试")
            elif synced_cash <= 0:
                raise ValueError(
                    f"可用资金为 {synced_cash:.2f} 元，不足以启动实盘：请先入金或刷新资金快照")
            else:
                # 多实例共享同一个券商账户：availableAmount 只扣了已成交的成本，
                # 不知道引擎里还有几个实例各自承诺"我还可能买多少"。若不预留，
                # N 个实例会同时对同一笔钱下单 → 柜台连续废单/实际超配。
                reserved, holders = await self._live_reserved(
                    channel=channel, owner_scope=owner_scope,
                    owner_id=owner_id, account_slot=account_slot,
                    exclude_strategy_id=strategy_id)
                available = synced_cash - reserved
                if available <= 0:
                    raise ValueError(
                        f"券商可用资金 {synced_cash:.2f} 元已被 {holders} 个其他运行中的"
                        f"实盘实例预留 {reserved:.2f} 元，没有可分配额度："
                        f"先停止其他实例或追加资金后重试")
                capital = available
        else:
            channel = "paper"
            funds_source = "manual"
            # 模拟盘本金按用户填的算，不再静默抬到 1 万（2026-11-21 修）：
            # 前端输入框已允许小额，引擎再改数会让用户以为"我填的没生效"。
            if float(capital) <= 0:
                raise ValueError(
                    f"模拟盘本金必须大于 0（当前 {float(capital):.2f} 元）")

        dup = [r for r in self.store.list(status="running")
               if r.strategy_id == strategy_id]
        if dup:
            raise ValueError(f"策略 {strategy.name} 已在运行中（实例 {dup[0].id}），先停止再重新启动")

        run = RunInstance(
            id=uuid.uuid4().hex[:12],
            strategy_id=strategy_id,
            strategy_name=strategy.name,
            mode=mode,
            channel=channel,
            symbols=clean_symbols,
            symbols_source=symbols_source,
            # 不再对 sim 做 1 万下限：前端输入什么就落什么（0 已在上面拒绝）
            capital=float(capital),
            tick_interval=max(int(tick_interval), 15),
            status="running",
            owner_scope=owner_scope,
            owner_id=owner_id,
            account_slot=int(account_slot or 0),
        )
        run.phase, run.next_open_at = _current_phase(datetime.now())
        self._phases[run.id] = (run.phase, run.next_open_at)
        self._init_risk_gate(run, strategy)
        self.store.create(run)
        self._launch(run)
        self.store.add_event(run.id, "info",
                             detail={"event": "started", "mode": mode,
                                     "channel": channel,
                                     "capital": run.capital,
                                     "capitalSource": "channel" if mode == "live" and funds_source != "manual" else "manual",
                                     "symbols": clean_symbols,
                                     "symbolsSource": symbols_source})
        if symbols_source == "auto":
            self.store.add_event(
                run.id, "info",
                detail={"event": "auto_universe_pending",
                        "note": (f"标的留空：开盘后自动选股"
                                 f"（全A成交额前 {_AUTO_UNIVERSE_TOP_N}）")})
        if symbols_source == "sector":
            self.store.add_event(
                run.id, "info",
                detail={"event": "sector_universe",
                        "sector": sector_pool,
                        "symbols": len(clean_symbols),
                        "note": (f"标的池取自板块 {sector_pool} 的当日成分"
                                 f"（{len(clean_symbols)} 只，运行时不会自动跟随成分调整）")})
        if run.phase == "waiting_open":
            at = (run.next_open_at[11:16]
                  if len(run.next_open_at) >= 16 else "09:30")
            self.store.add_event(
                run.id, "info",
                detail={"event": "waiting_open",
                        "nextOpenAt": run.next_open_at,
                        "note": f"等待开盘 {at}"})
        await self._sync_strategy_status(run, "start")
        return run

    async def stop_run(self, run_id: str) -> RunInstance:
        run = self.store.get(run_id)
        if run is None:
            raise ValueError(f"运行实例 {run_id} 不存在")
        task = self._tasks.pop(run_id, None)
        if task:
            task.cancel()
        self._stop_runtimes(run_id)
        self._risk_gates.pop(run_id, None)
        self._phases.pop(run_id, None)
        self.store.update_phase(run_id, "stopped")
        self.store.update_status(run_id, "stopped")
        self.store.add_event(run_id, "info", detail={"event": "stopped"})
        run.status = "stopped"
        await self._sync_strategy_status(run, "stop")
        return self.store.get(run_id) or run

    async def delete_run(self, run_id: str) -> None:
        run = self.store.get(run_id)
        if run is None:
            raise ValueError(f"运行实例 {run_id} 不存在")
        if run.status == "running":
            raise ValueError("运行中的实例不能删除，请先停止")
        self._stop_runtimes(run_id)
        self._risk_gates.pop(run_id, None)
        self._phases.pop(run_id, None)
        self.store.delete(run_id)

    async def manual_tick(self, run_id: str) -> dict[str, Any]:
        """手动触发一次 tick（不受交易时段限制，用于演示与验证链路）。"""
        run = self.store.get(run_id)
        if run is None:
            raise ValueError(f"运行实例 {run_id} 不存在")
        if run.status != "running":
            raise ValueError("实例已停止，无法执行 tick")
        return await self._tick(run, manual=True)

    async def live_force_exit(self, run_id: str, symbol: str, qty: int,
                              price: float, *, reason: str) -> dict[str, Any]:
        """系统级风控兜底：按 run 归属提交实盘卖出。

        走与 tick 相同的 ``_exec_sell`` 路径（通道就绪校验 + 交易规则 + 委托台账），
        因此不会绕过风控直接发单；这里只是把触发方从策略换成了后台兜底。
        已有未成交卖出委托时拒绝重复发单（持仓要等对账才更新）。
        """
        run = self.store.get(run_id)
        if run is None or run.status != "running" or run.mode != "live":
            return {"ok": False, "reason": "运行实例不在实盘运行状态"}
        parts = _split_symbol(symbol)
        if parts is None:
            return {"ok": False, "reason": f"标的格式无法识别：{symbol}"}
        held = int((run.positions or {}).get(symbol, 0))
        qty = min(max(0, int(qty)), held)
        if qty <= 0:
            return {"ok": False, "reason": f"本实例无 {symbol} 可卖持仓"}
        for order in self.store.list_open_orders(run.id):
            if order["symbol"] == symbol and order["side"] == "sell":
                return {"ok": False,
                        "reason": f"{symbol} 已有未成交的卖出委托，等待成交确认"}
        market, code = parts
        intent = TradeIntent(side="sell", date=datetime.now().date().isoformat(),
                             price=price, size=qty, reason=reason)
        result = await self._exec_sell(run, symbol, market, code, price,
                                       intent, {})
        if result.get("ok"):
            # 提交成功但未成交：实例内部持仓已与真实账户不一致，丢弃重建
            self._drop_runtime(run.id, symbol)
        return result

    async def reconcile_live(self, run_id: str) -> RunInstance | None:
        """外部对账入口（系统风控兜底用）：tick 停摆时也要拿到成交/废单结果。

        对账原本只在 ``_tick`` 里做。兜底提交的卖出若一直得不到确认，持仓和
        委托状态会停在旧值：要么对同一笔持仓反复判断，要么被「未完成委托」
        永久拦住。这里复用同一套对账逻辑，失败只记日志、不阻断风控扫描。
        """
        run = self.store.get(run_id)
        if run is None or run.mode != "live":
            return run
        try:
            await self._reconcile_orders(run)
        except Exception as exc:  # noqa: BLE001 - 对账失败不阻断后台兜底
            logger.warning("运行实例 %s 委托对账失败：%s", run_id, exc)
        return self.store.get(run_id) or run

    # --- 内部实现 -------------------------------------------------------------

    def _launch(self, run: RunInstance) -> None:
        old = self._tasks.get(run.id)
        if old and not old.done():
            return
        if self._bridge is not None:
            # 内核侧：任务挂在桥接的作业上，由客户端 pump/resume 驱动
            self._tasks[run.id] = self._bridge.spawn(run.id, self._loop(run.id))
            return
        self._tasks[run.id] = asyncio.create_task(self._loop(run.id))

    async def _loop(self, run_id: str) -> None:
        """tick 主循环：交易时段按 tick_interval，收盘后显示等待开盘。"""
        while True:
            try:
                if not await self._loop_once(run_id):
                    return
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 循环本身不允许死
                logger.exception("运行实例 %s 循环异常：%s", run_id, exc)
                await self._pause(_OFFLINE_SLEEP_SECS)

    async def _loop_once(self, run_id: str) -> bool:
        run = self.store.get(run_id)
        if run is None or run.status != "running":
            return False
        now = datetime.now()
        if is_trading_hours(now):
            self._set_phase(run_id, "trading")
            try:
                await self._tick(run)
            except Exception as exc:  # noqa: BLE001
                logger.warning("运行实例 %s tick 失败：%s", run_id, exc)
                self.store.update_status(run_id, "running",
                                         f"最近 tick 失败：{exc}")
                self.store.add_event(run_id, "error",
                                     detail={"event": "tick_failed",
                                             "error": str(exc)})
            await self._pause(run.tick_interval)
        else:
            phase, next_open = _current_phase(now)
            self._set_phase(run_id, phase, next_open)
            sleep_secs = _OFFLINE_SLEEP_SECS
            if next_open:
                try:
                    remain = (datetime.fromisoformat(next_open)
                              - now).total_seconds()
                    sleep_secs = max(15, min(_OFFLINE_SLEEP_SECS,
                                             remain + 5))
                except ValueError:
                    pass
            await self._pause(sleep_secs)
        return True

    def _set_phase(self, run_id: str, phase: str,
                   next_open_at: str = "") -> None:
        """只在阶段变化时写库/落事件，避免非交易时段每轮刷屏。"""
        current = (phase, next_open_at)
        previous = self._phases.get(run_id)
        if previous == current:
            return
        self._phases[run_id] = current
        self.store.update_phase(run_id, phase, next_open_at)
        if phase == "waiting_open":
            at = next_open_at[11:16] if len(next_open_at) >= 16 else "09:30"
            self.store.add_event(
                run_id, "info",
                detail={"event": "waiting_open", "nextOpenAt": next_open_at,
                        "note": f"等待开盘 {at}"})
        elif phase == "trading" and previous and previous[0] == "waiting_open":
            self.store.add_event(run_id, "info",
                                 detail={"event": "market_open"})

    async def _tick(self, run: RunInstance, *, manual: bool = False) -> dict[str, Any]:
        executed: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        open_symbols: set[str] = set()
        if run.mode == "live":
            # 先对账未完成委托：成交后才更新持仓/建议，避免把“已提交”当“已成交”
            try:
                await self._reconcile_orders(run)
                refreshed = self.store.get(run.id)
                if refreshed is not None:
                    run = refreshed
            except Exception as exc:  # noqa: BLE001 - 对账失败不阻断本 tick
                logger.warning("运行实例 %s 委托对账失败：%s", run.id, exc)
                self.store.add_event(
                    run.id, "error",
                    detail={"event": "order_reconcile_failed",
                            "error": str(exc)})
            open_symbols = {o["symbol"]
                            for o in self.store.list_open_orders(run.id)}
        if run.symbols_source == "auto":
            # 自动选股：空标的时每日开盘扫描一次；选中后照常按标的跑策略
            await self._refresh_auto_symbols(run, manual=manual)
            if not run.symbols:
                skipped.append({
                    "symbol": "",
                    "reason": (self._auto_note.get(run.id)
                               or "自动选股：本次未选出标的")})
        try:
            strategy = await self.strategy_service.get(run.strategy_id)
        except Exception as exc:  # noqa: BLE001
            skipped.append({"symbol": "", "reason": f"读取策略失败：{exc}"})
            return self._finish_tick(run, executed, skipped)
        if strategy is None:
            skipped.append({"symbol": "", "reason": "策略已被删除，运行实例失效"})
            return self._finish_tick(run, executed, skipped)
        manifest = strategy.data_requirements or {}
        if manifest.get("crossSection"):
            return await self._tick_cross(
                run, strategy, manifest, manual=manual,
                open_symbols=open_symbols, executed=executed, skipped=skipped)

        for symbol in run.symbols:
            parts = _split_symbol(symbol)
            if parts is None:
                skipped.append({"symbol": symbol, "reason": "标的格式无法识别"})
                continue
            market_name, code = parts
            # 契约先看清再取数：声明了运行时投递不了的能力（如财务/板块），
            # 拿日线硬跑就是「用假数据出信号」，必须显式跳过并说明原因。
            try:
                strategy = await self.strategy_service.get(run.strategy_id)
            except Exception as exc:  # noqa: BLE001
                skipped.append({"symbol": symbol, "reason": f"读取策略失败：{exc}"})
                continue
            if strategy is None:
                skipped.append({"symbol": symbol, "reason": "策略已被删除，运行实例失效"})
                continue
            manifest = strategy.data_requirements or {}
            unsupported = runtime_unsupported(manifest, mode=run.mode)
            if unsupported:
                skipped.append({
                    "symbol": symbol,
                    "reason": ("策略声明了当前运行时不支持的数据能力："
                               + "、".join(unsupported)
                               + "（当前只投递日线、涨停池和证券画像）"),
                })
                continue
            # 契约要多少历史就给多少（默认仍 200，存量行为不变）；
            # 上限由 manifest/gate 保证不会超过 MAX_RUNTIME_BARS。
            window = min(
                max(_WINDOW_BARS, int(manifest.get("historyBars") or 0)),
                MAX_RUNTIME_BARS)
            quote = await self._io("klines", {
                "market": market_name, "code": code,
                "count": window, "interval": "day"})
            if quote.get("unavailable"):
                skipped.append({"symbol": symbol,
                                "reason": f"行情不可用：{quote.get('error', '')}"})
                continue
            if quote.get("error"):
                skipped.append({"symbol": symbol,
                                "reason": f"行情异常：{quote['error']}"})
                continue
            source, klines = quote["source"], quote["bars"]

            # 实盘绝不允许用离线样例行情生成信号（PA-02：不许伪装成真实行情）
            if source == "offline_sample" and run.mode == "live":
                skipped.append({"symbol": symbol,
                                "reason": "行情不可用（仅离线样例），实盘 tick 拒绝执行"})
                continue

            # 一次调用只装 manifest 要求的数据：日线 + P3b 派生线。
            # 派生结果缺失由 attach_derived 显式报错，不拿 0 冒充“非涨停”。
            bundle = build_bundle(manifest, klines, source=source)
            try:
                bundle = attach_derived(
                    bundle, self.data_store, symbol,
                    required=manifest.get("required") or [],
                    optional=manifest.get("optional") or [])
            except DerivedCoverageError as exc:
                skipped.append({"symbol": symbol, "reason": str(exc)})
                continue

            # 同一标的还有未确认成交的委托时不再发新单，避免重复买入/卖出
            if symbol in open_symbols:
                skipped.append({"symbol": symbol,
                                "reason": "有未完成的实盘委托，等待成交确认"})
                continue

            # 止损止盈独立于策略：即使策略实例异常，也要保护已有持仓
            risk_intents = await self._risk_exits(run, symbol, bundle.bars)
            intents: list[TradeIntent] = []
            try:
                runtime = await self._runtime_for(run, symbol, code, strategy)
                intents = await asyncio.to_thread(runtime.push, bundle.bars)
            except (SignalProbeError, BacktestUnavailable) as exc:
                self._drop_runtime(run.id, symbol)
                skipped.append({"symbol": symbol, "reason": str(exc)})
            except Exception as exc:  # noqa: BLE001
                self._drop_runtime(run.id, symbol)
                skipped.append({"symbol": symbol, "reason": f"信号探测失败：{exc}"})

            # 主动止损/止盈优先于策略信号；命中后本 bar 不再处理策略买入
            pending: list[tuple[TradeIntent, bool]] = [
                (intent, True) for intent in risk_intents]
            pending.extend((intent, False) for intent in intents
                           if intent.side in ("buy", "sell"))
            await self._apply_pending(
                run, symbol=symbol, market=market_name, code=code,
                source=source, bars=bundle.bars, pending=pending,
                manual=manual, executed=executed, skipped=skipped)

        return self._finish_tick(run, executed, skipped)

    async def _apply_pending(
        self, run: RunInstance, *,
        symbol: str, market: str, code: str, source: str,
        bars: list[dict[str, Any]],
        pending: list[tuple[TradeIntent, bool]], manual: bool,
        executed: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
    ) -> None:
        """执行一组「风控卖出 + 策略信号」，同一根 K 线只执行一次。"""
        if not pending:
            return
        failed_strategy = False
        risk_blocked = False
        for intent, is_risk_exit in pending:
            if not manual and not is_risk_exit:
                seen = self.store.latest_signal_date(run.id, symbol)
                if seen == intent.date:
                    continue  # 同一根 K 线只执行一次（防重启/重复推送）
            outcome = await self._execute(run, symbol, market, code,
                                          intent, bars)
            if outcome["ok"]:
                is_pending = bool(outcome.get("pending"))
                executed.append({**outcome, "side": intent.side,
                                 "symbol": symbol,
                                 "signalDate": intent.date,
                                 "source": "risk" if is_risk_exit else "strategy"})
                self.store.add_event(
                    run.id, "signal", symbol=symbol, side=intent.side,
                    qty=outcome.get("qty", 0), price=intent.price,
                    detail={"signalDate": intent.date,
                            "marketSource": source,
                            "mode": run.mode, "channel": run.channel,
                            "riskExit": is_risk_exit,
                            "execution": ("submitted" if is_pending
                                          else "filled"),
                            "clientOrderId": outcome.get("clientOrderId", ""),
                            "detail": outcome.get("detail", "")})
                if is_pending:
                    # 提交成功但未成交：实例内部已模拟成交，必须丢弃重建，
                    # 下次用真实持仓重放；成交结果由对账回写。
                    self._drop_runtime(run.id, symbol)
                    break
                await self._record_signal_ledger(
                    run, market, code, intent, outcome, is_risk_exit)
                if is_risk_exit:
                    break  # 已清仓，不再执行同一根 bar 的策略信号
            else:
                skipped.append({"symbol": symbol,
                                "reason": outcome.get("reason", "")})
                self.store.add_event(
                    run.id, "error", symbol=symbol, side=intent.side,
                    qty=intent.size or 0, price=intent.price,
                    detail={"reason": outcome.get("reason", ""),
                            "signalDate": intent.date,
                            "riskExit": is_risk_exit})
                if is_risk_exit:
                    risk_blocked = True
                    break  # 止损被拦时不允许再执行策略买入
                failed_strategy = True

        # 执行失败说明实例内部成交与真实账户已不一致（如 T+1/通道拒单/
        # 策略风控拦截）：丢掉实例，下次用真实持仓重建并重放当前 bar，
        # 既避免状态漂移，也让被拦的信号有机会重试。
        if failed_strategy or risk_blocked:
            self._drop_runtime(run.id, symbol)

    def _finish_tick(self, run: RunInstance,
                     executed: list[dict[str, Any]],
                     skipped: list[dict[str, Any]]) -> dict[str, Any]:
        """统一收尾：心跳 + 跳过原因落库/落事件。"""
        self.store.mark_tick(run.id)
        reason = "；".join(
            str(s.get("reason") or "").strip() for s in skipped if s.get("reason"))
        if reason:
            self.store.update_status(run.id, "running", reason)
            if reason != (run.last_error or ""):
                self.store.add_event(
                    run.id, "info",
                    detail={"event": "tick_skipped", "items": skipped})
        elif run.last_error:
            self.store.update_status(run.id, "running", "")
        return {"executed": executed, "skipped": skipped}

    async def _tick_cross(
        self, run: RunInstance, strategy: Any, manifest: dict[str, Any], *,
        manual: bool, open_symbols: set[str],
        executed: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """横截面 tick：一次取全部标的日线，重放到最新交易日后执行信号。"""
        unsupported = runtime_unsupported(manifest, mode=run.mode)
        if unsupported:
            skipped.append({
                "symbol": "",
                "reason": ("策略声明了当前运行时不支持的数据能力："
                           + "、".join(unsupported)),
            })
            return self._finish_tick(run, executed, skipped)

        symbols: list[str] = []
        seen_keys: set[Any] = set()
        for raw in run.symbols:
            parts = _split_symbol(raw)
            key: Any = parts or str(raw)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            symbols.append(raw)
        symbols = symbols[:50]
        if len(symbols) < 2:
            skipped.append({
                "symbol": "",
                "reason": "横截面运行至少需要 2 个标的：请在启动时填写标的池，或留空走自动选股",
            })
            return self._finish_tick(run, executed, skipped)

        window = min(
            max(_WINDOW_BARS, int(manifest.get("historyBars") or 0)),
            MAX_RUNTIME_BARS)
        frames: dict[str, list[dict[str, Any]]] = {}
        sources: dict[str, str] = {}
        for symbol in symbols:
            parts = _split_symbol(symbol)
            if parts is None:
                skipped.append({"symbol": symbol, "reason": "标的格式无法识别"})
                continue
            market_name, code = parts
            quote = await self._io("klines", {
                "market": market_name, "code": code,
                "count": window, "interval": "day"})
            if quote.get("unavailable"):
                skipped.append({"symbol": symbol,
                                "reason": f"行情不可用：{quote.get('error', '')}"})
                continue
            if quote.get("error"):
                skipped.append({"symbol": symbol,
                                "reason": f"行情异常：{quote['error']}"})
                continue
            source, klines = quote["source"], quote["bars"]
            if source == "offline_sample" and run.mode == "live":
                skipped.append({"symbol": symbol,
                                "reason": "行情不可用（仅离线样例），实盘 tick 拒绝执行"})
                continue
            try:
                bundle = attach_derived(
                    build_bundle(manifest, klines, source=source),
                    self.data_store, symbol,
                    required=manifest.get("required") or [],
                    optional=manifest.get("optional") or [])
            except DerivedCoverageError as exc:
                skipped.append({"symbol": symbol, "reason": str(exc)})
                continue
            if len(bundle.bars) < 2:
                skipped.append({"symbol": symbol, "reason": "日线不足 2 根，跳过横截面回放"})
                continue
            frames[symbol] = bundle.bars
            sources[symbol] = source

        if len(frames) < 2:
            skipped.append({
                "symbol": "",
                "reason": (f"横截面运行至少需要 2 个标的的日线，当前只有 {len(frames)} 个："
                           "先同步/检查标的池"),
            })
            return self._finish_tick(run, executed, skipped)

        positions: dict[str, tuple[int, float]] = {}
        for symbol in frames:
            _, qty, avg_cost = await self._seed_account(run, symbol)
            positions[symbol] = (int(qty), float(avg_cost or 0.0))
        runtime = CrossSectionRuntime(
            make_strategy_factory(strategy.code),
            initial_cash=float(run.capital),
            positions=positions,
        )
        try:
            intents = await asyncio.to_thread(runtime.push, frames)
        except (SignalProbeError, BacktestUnavailable) as exc:
            skipped.append({"symbol": "", "reason": f"横截面信号失败：{exc}"})
            return self._finish_tick(run, executed, skipped)
        except Exception as exc:  # noqa: BLE001
            skipped.append({"symbol": "", "reason": f"横截面信号异常：{exc}"})
            return self._finish_tick(run, executed, skipped)

        by_symbol: dict[str, list[TradeIntent]] = {}
        for intent in intents:
            if intent.side not in ("buy", "sell"):
                continue
            target = intent.symbol or ""
            if target in frames:
                by_symbol.setdefault(target, []).append(intent)
        source_values = set(sources.values())
        source_label = next(iter(source_values)) if len(source_values) == 1 else "mixed"

        for symbol, bars in frames.items():
            parts = _split_symbol(symbol)
            if parts is None:
                continue
            market_name, code = parts
            if symbol in open_symbols:
                skipped.append({"symbol": symbol,
                                "reason": "有未完成的实盘委托，等待成交确认"})
                continue
            risk_intents = await self._risk_exits(run, symbol, bars)
            pending: list[tuple[TradeIntent, bool]] = [
                (intent, True) for intent in risk_intents]
            pending.extend((intent, False) for intent in by_symbol.get(symbol, []))
            await self._apply_pending(
                run, symbol=symbol, market=market_name, code=code,
                source=source_label, bars=bars, pending=pending,
                manual=manual, executed=executed, skipped=skipped)
        return self._finish_tick(run, executed, skipped)

    # --- 自动选股（标的留空时，每日开盘扫全A成交额前 50 再用策略信号筛） ---------

    async def _refresh_auto_symbols(self, run: RunInstance, *,
                                    manual: bool = False) -> None:
        day = datetime.now().date().isoformat()
        if self._auto_scan_day.get(run.id) == day:
            return
        now = datetime.now()
        if not manual and now.time() < _AUTO_SCAN_START:
            self._auto_note[run.id] = (
                "自动选股：等待开盘后扫描"
                f"（{_AUTO_SCAN_START.strftime('%H:%M')} 之后）")
            return
        retry_at = self._auto_scan_retry_at.get(run.id)
        if retry_at is not None and now < retry_at:
            return
        try:
            await self._auto_scan(run)
        except MarketUnavailable as exc:
            self._auto_scan_failed(run, f"自动选股失败：行情不可用（{exc}）")
        except Exception as exc:  # noqa: BLE001 - 选股失败不拖垮运行循环
            logger.warning("运行实例 %s 自动选股失败：%s", run.id, exc)
            self._auto_scan_failed(run, f"自动选股失败：{exc}")

    def _auto_scan_failed(self, run: RunInstance, reason: str) -> None:
        changed = self._auto_note.get(run.id) != reason
        self._auto_note[run.id] = reason
        self._auto_scan_retry_at[run.id] = (
            datetime.now() + timedelta(seconds=_AUTO_SCAN_RETRY_SECS))
        if changed:
            self.store.add_event(
                run.id, "error",
                detail={"event": "auto_universe_failed", "reason": reason})

    async def _auto_scan(self, run: RunInstance) -> None:
        """一轮自动选股：成交额榜 → 逐只跑策略买入信号 → 资金可买性过滤 → 落库。"""
        async with self._auto_scan_lock:
            top = await self._turnover_top()
        strategy = await self.strategy_service.get(run.strategy_id)
        if strategy is None:
            raise SignalProbeError("策略已被删除，运行实例失效")
        manifest = strategy.data_requirements or {}
        if manifest.get("crossSection"):
            # 横截面策略自己会在 next() 里从 self.datas 选股；这里不做单标的
            # 买入信号预筛，否则会把「策略想看的整池」提前砍成少数几只。
            selected = [it for it in top if float(it.get("price") or 0) > 0]
            scanned = len(top)
            errors = 0
            blocked = 0
        else:
            # 涨停/停牌标的买不进，先过滤再跑日线信号；否则会先占一个自动选股
            # 名额，再在 _exec_buy 里被交易规则拒绝，既浪费扫描也可能反复报错。
            pool: list[dict[str, Any]] = []
            for item in top:
                if not await self._auto_buy_blocked(item):
                    pool.append(item)
            blocked = len(top) - len(pool)
            selected, scanned, errors = await self._scan_entry_signals(
                run, strategy, pool)

        # 已有持仓必须保留（策略要靠它出卖出信号），不参与“前 50”名额竞争
        held = [s for s in run.symbols
                if int(run.positions.get(s) or 0) > 0]
        slots = max(0, _AUTO_UNIVERSE_TOP_N - len(held))
        chosen = selected[:slots]

        # 单标的预算 = 资金 / 总标的数；买不起一手的直接剔除，
        # 否则策略在 _target_size 里会算出 0 手、永远不出信号
        while chosen:
            budget = float(run.capital) / max(1, len(chosen) + len(held))
            keep = [c for c in chosen if _lot_size(budget, c["price"]) >= 100]
            if len(keep) == len(chosen):
                break
            chosen = keep
        affordable = len(chosen)

        new_symbols = held + [c["symbol"] for c in chosen
                              if c["symbol"] not in held]
        if new_symbols != run.symbols:
            for stale in [s for s in run.symbols if s not in new_symbols]:
                self._drop_runtime(run.id, stale)
            run.symbols = new_symbols
            self.store.update_symbols(run.id, new_symbols)

        self._auto_scan_day[run.id] = datetime.now().date().isoformat()
        self._auto_scan_retry_at.pop(run.id, None)

        if manifest.get("crossSection"):
            if affordable == 0:
                budget = float(run.capital) / max(1, len(selected) + len(held))
                note = (f"横截面整池：成交额前 {len(top)} 只，但单标的预算 "
                        f"{budget:.2f} 元不足一手，已全部跳过（提高资金或减少标的数）")
            else:
                note = (f"横截面整池：成交额前 {len(top)} 只，按资金可买性选入 "
                        f"{affordable} 只")
        elif not selected:
            note = (f"自动选股：候选 {len(top)} 只（全A成交额前 "
                    f"{_AUTO_UNIVERSE_TOP_N}）"
                    + (f"，涨停/不可买过滤 {blocked} 只" if blocked else "")
                    + "，今日无买入信号")
        elif affordable == 0:
            budget = float(run.capital) / max(1, len(selected) + len(held))
            note = (f"自动选股：{len(selected)} 只出买入信号"
                    + (f"，涨停/不可买过滤 {blocked} 只" if blocked else "")
                    + f"，但单标的预算 {budget:.2f} 元不足一手，已全部跳过"
                    "（提高资金或减少标的数）")
        else:
            note = (f"自动选股：候选 {len(top)} 只"
                    + (f"，涨停/不可买过滤 {blocked} 只" if blocked else "")
                    + f"，信号 {len(selected)} 只，选中 {len(chosen)} 只")
        self._auto_note[run.id] = note
        self.store.add_event(
            run.id, "info",
            detail={"event": "auto_universe",
                    "universe": len(top),
                    "candidateCount": _AUTO_UNIVERSE_TOP_N,
                    "scanned": scanned,
                    "scanErrors": errors,
                    "signals": 0 if manifest.get("crossSection") else len(selected),
                    "filtered": blocked,
                    "selected": new_symbols,
                    "affordable": affordable,
                    "note": note})

    async def _auto_buy_blocked(self, item: dict[str, Any]) -> bool:
        """自动选股阶段先判一次「买入规则」：涨停等不可买标的不占名额。

        用快照里的 ``price/prev_close`` 调同一个 ``TradingRules.can_buy``，
        避免这里一套口径、执行时又一套口径。缺价/缺昨收时不在选股阶段拦，
        交给执行阶段按真实 K 线再判。
        """
        config = await self._io("rule_config")
        if not config.get("price_limit"):
            return False
        code = str(item.get("code") or "").strip()
        try:
            price = float(item.get("price") or 0)
            prev_close = float(item.get("prev_close") or 0)
        except (TypeError, ValueError):
            return False
        if not code or price <= 0 or prev_close <= 0:
            return False
        check = await self._io("rule_check", {
            "side": "buy", "code": code, "price": price, "qty": 100,
            "bar": {"prev_close": prev_close}})
        return not check.get("ok")

    async def _turnover_top(self) -> list[dict[str, Any]]:
        """全 A 成交额榜前 N（按日缓存，多个运行实例共用一次扫描）。"""
        day = datetime.now().date().isoformat()
        if self._universe_day == day and self._universe_top:
            return self._universe_top
        items = await self._io("catalog",
                               {"max_items": _AUTO_UNIVERSE_MAX_ITEMS})
        if not items:
            raise MarketUnavailable("A 股目录为空（stock-cn 无返回）")
        snaps = await self._io("quotes", {"symbols": [i["symbol"] for i in items]})
        ranked = sorted(
            (s for s in snaps if s.get("price", 0) > 0),
            key=lambda s: float(s.get("amount") or 0), reverse=True,
        )[:_AUTO_UNIVERSE_TOP_N]
        if not ranked:
            raise MarketUnavailable("实时快照全为空，无法生成成交额榜")
        self._universe_day = day
        self._universe_top = ranked
        return ranked

    async def _scan_entry_signals(
        self, run: RunInstance, strategy: Any,
        candidates: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], int, int]:
        """逐只回放日线，命中策略买入信号才纳入。返回 (命中, 扫描数, 错误数)。"""
        factory = make_strategy_factory(strategy.code)
        selected: list[dict[str, Any]] = []
        scanned = 0
        errors = 0
        for item in candidates:
            market_name = str(item.get("market") or "")
            code = str(item.get("code") or "")
            if not market_name or not code:
                errors += 1
                continue
            quote = await self._io("klines", {
                "market": market_name, "code": code,
                "count": _WINDOW_BARS, "interval": "day"})
            if quote.get("error") or quote.get("unavailable"):
                # 单只失败不影响整榜
                logger.debug("自动选股 K 线失败 %s：%s", item.get("symbol"),
                             quote.get("error"))
                errors += 1
                continue
            bars = quote["bars"]
            if not bars or len(bars) < 3:
                errors += 1
                continue
            manifest = strategy.data_requirements or {}
            if runtime_unsupported(manifest, mode=run.mode):
                errors += 1
                continue
            try:
                bars = attach_derived(
                    build_bundle(manifest, bars), self.data_store, code,
                    required=manifest.get("required") or [],
                    optional=manifest.get("optional") or []).bars
            except DerivedCoverageError:
                errors += 1
                continue
            scanned += 1
            runtime: StrategyRuntime | None = None
            try:
                runtime = StrategyRuntime(
                    factory, symbol=code,
                    initial_cash=float(run.capital), position_qty=0)
                intents = await asyncio.to_thread(runtime.push, bars)
            except Exception as exc:  # noqa: BLE001
                logger.debug("自动选股信号失败 %s：%s", item.get("symbol"), exc)
                errors += 1
                continue
            finally:
                if runtime is not None:
                    runtime.stop()
            if any(i.side == "buy" for i in intents):
                selected.append(item)
        return selected, scanned, errors

    async def _execute(self, run: RunInstance, symbol: str, market: str,
                       code: str, intent: TradeIntent,
                       klines: list[dict[str, Any]]) -> dict[str, Any]:
        """把一个买卖意图经过风控后落到 sim 账本或 live 通道。"""
        price = float(intent.price or self._last_price(klines))
        if price <= 0:
            return {"ok": False, "reason": f"最新价异常（{price}），跳过执行"}
        bar = self._bar_context(klines, intent.date)
        if intent.side == "buy":
            return await self._exec_buy(run, symbol, market, code, price,
                                        intent, bar)
        if intent.side == "sell":
            return await self._exec_sell(run, symbol, market, code, price,
                                         intent, bar)
        return {"ok": False, "reason": f"未知信号方向 {intent.side}"}

    async def _exec_buy(self, run: RunInstance, symbol: str, market: str,
                        code: str, price: float, intent: TradeIntent,
                        bar: dict[str, Any]) -> dict[str, Any]:
        paper = await self._paper_state(run) if run.mode == "sim" else {}
        # 预算双约束：单标的口径 + 本 run 尚未投入的本金余额（防累计超额建仓）
        budget = min(self._symbol_budget(run),
                     await self._remaining_capital(run, paper))
        if budget <= 0:
            # 本金已投满：在过闸门之前就退出，避免每根 bar 都留下一条买入被拒不
            # 清不楚的跳过记录，也避免策略风控闸门把这次失败算成一次信号
            return {"ok": False,
                    "reason": (f"本 run 本金已投满（上限 {float(run.capital):.2f}），"
                               f"不再买入 {symbol}")}
        max_qty = _lot_size(min(budget, float(paper.get("cash") or 0.0)), price) \
            if run.mode == "sim" else _lot_size(budget, price)
        qty = _desired_qty(intent, max_qty)
        if qty <= 0:
            return {"ok": False, "reason": f"单标的可用资金不足（{budget:.2f}）"}
        ok, reason = await self._pre_buy(run, symbol, code, price, qty, bar)
        if not ok:
            return {"ok": False, "reason": reason}

        if run.mode == "sim":
            result = await self._io("paper_buy", {
                "run": brief_run(run), "symbol": symbol,
                "qty": qty, "price": price})
            if not result.get("ok"):
                return {"ok": False, "reason": f"模拟盘买入失败：{result.get('reason')}"}
            await self._sync_from_paper(run, symbol, side="buy", qty=qty)
            self._after_buy(run, symbol, qty, price)
            return {"ok": True, "qty": qty,
                    "fill_price": price,
                    "value": result.get("value"),
                    "commission": result.get("commission", 0.0),
                    "stamp_duty": result.get("stamp_duty", 0.0),
                    "transfer_fee": result.get("transfer_fee", 0.0),
                    "total_fee": result.get("total_fee", 0.0),
                    "fee_source": "paper",
                    "detail": f"模拟盘买入 {symbol} x{qty} @ {price:.2f}"}

        # 常驻实例已能看到本 run 持仓，重复买入也在这里兜底忽略
        if int(run.positions.get(symbol, 0)) > 0:
            return {"ok": False,
                    "reason": f"本 run 已持有 {symbol}，忽略重复买入信号"}
        gate = await self.channel_readiness(run.channel)
        if not gate["ready"]:
            return {"ok": False, "reason": f"通道 {run.channel} 未就绪：{gate['reason']}"}
        coid = self._new_client_order_id(run, code)
        res = await self._io("submit", {
            "channel": run.channel, "side": "buy", "code": code,
            "qty": qty, "price": price, "client_order_id": coid})
        if not res.get("ok"):
            reason = res.get("error") or res.get("message") or "通道拒绝"
            return {"ok": False, "reason": f"{run.channel} 买入失败：{reason}"}
        # 提交成功 ≠ 成交：先记委托，等对账确认成交后再更新持仓/建议
        self.store.create_order(coid, run.id, symbol, market, "buy", qty,
                                price, intent.date,
                                detail={"channel": run.channel,
                                        "entrustNo": res.get("entrustNo", "")})
        return {"ok": True, "qty": qty, "pending": True, "clientOrderId": coid,
                "detail": f"{run.channel} 买入委托已提交 {code} x{qty} @ {price:.2f}，待成交确认"}

    async def _exec_sell(self, run: RunInstance, symbol: str, market: str,
                         code: str, price: float, intent: TradeIntent,
                         bar: dict[str, Any]) -> dict[str, Any]:
        if run.mode == "sim":
            paper = await self._paper_state(run)
            pos = (paper.get("positions") or {}).get(symbol)
            if pos is None or int(pos.get("qty") or 0) <= 0:
                return {"ok": False, "reason": f"模拟盘未持有 {symbol}"}
            # 只允许卖本 run 自己的份额：GUEST 账本可能被多个 run 共用，
            # 缺省取账本全量会把别人买的仓平掉。
            run_qty = int(run.positions.get(symbol, 0))
            if run_qty <= 0:
                return {"ok": False,
                        "reason": f"本 run 未持有 {symbol}（账本里的仓位属于其他实例）"}
            available = int(pos.get("available_qty") or 0)
            qty = min(_desired_sell_qty(intent, run_qty), run_qty)
            qty = min(qty, available)
            if qty <= 0:
                return {"ok": False,
                        "reason": f"模拟盘无可用持仓（{symbol}，T+1 或未持仓）"}
            check = await self._check_sell(code, price, qty, bar,
                                           available=available, symbol=symbol)
            if not check[0]:
                return {"ok": False, "reason": check[1]}
            result = await self._io("paper_sell", {
                "run": brief_run(run), "symbol": symbol,
                "qty": qty, "price": price})
            if not result.get("ok"):
                return {"ok": False, "reason": f"模拟盘卖出失败：{result.get('reason')}"}
            await self._sync_from_paper(run, symbol, side="sell", qty=qty)
            self._after_sell(run, symbol, intent)
            return {"ok": True, "qty": qty,
                    "fill_price": price,
                    "value": result.get("value"),
                    "commission": result.get("commission", 0.0),
                    "stamp_duty": result.get("stamp_duty", 0.0),
                    "transfer_fee": result.get("transfer_fee", 0.0),
                    "total_fee": result.get("total_fee", 0.0),
                    "fee_source": "paper",
                    "detail": f"模拟盘卖出 {symbol} x{qty} @ {price:.2f}"}

        held = int(run.positions.get(symbol, 0))
        if held <= 0:
            return {"ok": False,
                    "reason": f"本运行实例未持有 {symbol}（卖出以本 run 成交为准），跳过"}
        qty = min(_desired_sell_qty(intent, held), held)
        check = await self._check_sell(code, price, qty, bar, available=held,
                                       symbol=symbol)
        if not check[0]:
            return {"ok": False, "reason": check[1]}
        gate = await self.channel_readiness(run.channel)
        if not gate["ready"]:
            return {"ok": False, "reason": f"通道 {run.channel} 未就绪：{gate['reason']}"}
        coid = self._new_client_order_id(run, code)
        res = await self._io("submit", {
            "channel": run.channel, "side": "sell", "code": code,
            "qty": qty, "price": price, "client_order_id": coid})
        if not res.get("ok"):
            reason = res.get("error") or res.get("message") or "通道拒绝"
            return {"ok": False, "reason": f"{run.channel} 卖出失败：{reason}"}
        self.store.create_order(coid, run.id, symbol, market, "sell", qty,
                                price, intent.date,
                                detail={"channel": run.channel,
                                        "entrustNo": res.get("entrustNo", "")})
        return {"ok": True, "qty": qty, "pending": True, "clientOrderId": coid,
                "detail": f"{run.channel} 卖出委托已提交 {code} x{qty} @ {price:.2f}，待成交确认"}

    async def _record_signal_ledger(self, run: RunInstance, market: str,
                                    code: str, intent: TradeIntent,
                                    outcome: dict[str, Any],
                                    is_risk_exit: bool) -> None:
        """已执行信号写入 strategy_signal，复用冲突检测/转建议闭环。

        台账写入失败绝不能影响交易主链路，只记一条 run 事件。
        """
        if self.advice is None:
            return
        prefix = "风控强制卖出" if is_risk_exit else "策略信号已自动执行"
        reason = f"[运行实例 {run.id}] {prefix}（{run.mode}）"
        if intent.reason:
            reason += f"：{intent.reason}"
        elif outcome.get("detail"):
            reason += f"：{outcome['detail']}"
        try:
            qty = int(outcome.get("qty") or 0)
            fill_price = outcome.get("fill_price")
            if fill_price is None:
                fill_price = intent.price
            fill_price = float(fill_price) if fill_price else None
            amount = (float(outcome.get("value"))
                      if outcome.get("value") is not None else None)
            if amount is None and fill_price and qty:
                amount = round(fill_price * qty, 2)
            fee_source = str(outcome.get("fee_source") or "")
            commission = outcome.get("commission")
            stamp_duty = outcome.get("stamp_duty")
            transfer_fee = outcome.get("transfer_fee")
            total_fee = outcome.get("total_fee")
            if total_fee is None:
                fee = await self._io("estimate_fee", {
                    "run": brief_run(run), "amount": amount or 0.0,
                    "side": intent.side})
                commission = fee.get("commission")
                stamp_duty = fee.get("stamp_duty")
                transfer_fee = fee.get("transfer_fee")
                total_fee = fee.get("total")
                fee_source = fee_source or "estimated"
            account = await self._io("account", {"run": brief_run(run)})
            profile = await self._io("fee_profile", {"run": brief_run(run)})
            req = StrategySignalCreate(
                strategy_id=run.strategy_id,
                symbol=code,
                market=market,
                side=intent.side,
                qty=qty,
                price_ref=float(intent.price) if intent.price else None,
                stop_loss=None,
                reason=reason,
                is_paper=(run.mode == "sim"),
                auto_executed=True,
                account_slot=int(getattr(run, "account_slot", 0) or 0),
                account_name=str((account or {}).get("name") or ""),
                fill_price=fill_price,
                amount=round(amount, 2) if amount is not None else None,
                commission=round(float(commission or 0), 2),
                stamp_duty=round(float(stamp_duty or 0), 2),
                transfer_fee=round(float(transfer_fee or 0), 2),
                total_fee=round(float(total_fee or 0), 2),
                fee_source=fee_source,
                fee_profile=dict(profile or {}),
            )
            await self.advice.create_signal(
                req, owner_scope=run.owner_scope, owner_id=run.owner_id)
        except Exception as exc:  # noqa: BLE001 - 台账故障不阻断交易
            logger.warning("运行实例 %s 写入策略信号台账失败：%s", run.id, exc)
            self.store.add_event(
                run.id, "error",
                detail={"event": "signal_ledger_failed",
                        "error": str(exc), "signalDate": intent.date})

    # --- 风控与状态同步 -------------------------------------------------------

    async def _bar_with_name(self, symbol: str, bar: dict[str, Any]) -> dict[str, Any]:
        """给规则引擎补上简称：ST 的 5% 只能靠名字判，日线里没有名字。

        快照是唯一的名字来源，拿不到就填空串——规则引擎会按板块判，
        宁可漏拦 ST，也不能把合法委托按 5% 误拒。查名失败绝不影响下单。
        """
        context = dict(bar or {})
        if context.get("name"):
            return context
        name = self._names.get(symbol, "")
        if not name:
            try:
                rows = await self._io("quotes", {"symbols": [symbol]})
            except Exception:  # noqa: BLE001 - 查名是尽力而为，失败就按板块判
                rows = []
            for row in rows or []:
                if str(row.get("symbol") or "").upper() != symbol.upper():
                    continue
                name = str(row.get("name") or "").strip()
                if name:
                    self._names[symbol] = name
                break
        if name:
            context["name"] = name
        return context

    async def _pre_buy(self, run: RunInstance, symbol: str, code: str,
                       price: float, qty: int,
                       bar: dict[str, Any]) -> tuple[bool, str]:
        bar = await self._bar_with_name(symbol, bar)
        check = await self._io("rule_check", {
            "side": "buy", "code": code, "price": price,
            "qty": qty, "bar": bar or {}})
        if not check.get("ok"):
            return False, f"交易规则拦截：{check.get('reason', '')}"
        gate = self._gate(run)
        value = price * qty
        result = gate.check_signal(
            symbol, value, await self._run_equity(run, symbol, price))
        if not result.ok:
            return False, f"策略风控拦截：{result.reason}"
        return True, ""

    async def _check_sell(self, code: str, price: float, qty: int,
                          bar: dict[str, Any],
                          *, available: int, symbol: str = "") -> tuple[bool, str]:
        if symbol:
            bar = await self._bar_with_name(symbol, bar)
        check = await self._io("rule_check", {
            "side": "sell", "code": code, "price": price, "qty": qty,
            "bar": bar or {}, "available": int(available)})
        if not check.get("ok"):
            return False, f"交易规则拦截：{check.get('reason', '')}"
        return True, ""

    async def _risk_exits(self, run: RunInstance, symbol: str,
                          klines: list[dict[str, Any]]) -> list[TradeIntent]:
        """按已启用的退出规则扫描本 run 持仓，命中则强制卖出。"""
        config = await self._io("risk_rules")
        if not config.get("enabled"):
            return []
        rules = [ExitRule(
            type=str(row.get("type") or ""),
            enabled=bool(row.get("enabled", True)),
            params=dict(row.get("params") or {}),
            priority=int(row.get("priority") or 50),
            scope=str(row.get("scope") or ""))
            for row in (config.get("rules") or [])]
        if not rules:
            return []

        if run.mode == "sim":
            paper = await self._paper_state(run)
            pos = (paper.get("positions") or {}).get(symbol)
            if pos is None or int(pos.get("qty") or 0) <= 0:
                return []
            # 只用本 run 的份额判定：账本里可能有别的实例买的同标的仓位，
            # 拿全量去算止损会对别人的仓发卖出意图
            qty = min(int(run.positions.get(symbol, 0)), int(pos.get("qty") or 0))
            if qty <= 0:
                return []
            avg_cost = float(pos.get("avg_cost") or 0)
            highest = float(pos.get("highest_price") or 0)
            opened_at = str(pos.get("opened_at") or "")
        else:
            qty = int(run.positions.get(symbol, 0))
            meta = run.position_meta.get(symbol) or {}
            avg_cost = float(meta.get("avg_cost") or 0)
            highest = float(meta.get("high") or 0)
            opened_at = str(meta.get("opened_at") or "")
        if qty <= 0 or avg_cost <= 0:
            return []

        price = self._last_price(klines)
        if run.mode == "live" and price > highest:
            # 移动止损依赖「持有期最高价」：实盘的 high 只在成交回写时写一次，
            # 不随行情推进就会永远等于买入价，TRAILING_STOP 形同虚设。
            meta = {k: dict(v) for k, v in run.position_meta.items()}
            entry = dict(meta.get(symbol) or {})
            entry["high"] = price
            meta[symbol] = entry
            run.position_meta = meta
            self.store.save_position_meta(run.id, meta)
            highest = price

        holding = _holding_minutes(opened_at)
        for rule in sorted(rules, key=lambda r: getattr(r, "priority", 50)):
            reason = evaluate_rule(
                rule, avg_cost=avg_cost, last_price=price, qty=qty,
                highest_price=highest, holding_minutes=holding,
                now=datetime.now())
            if reason:
                date = str(klines[-1].get("date") or klines[-1].get("day")
                            or "")[:10]
                return [TradeIntent(side="sell", date=date, price=price,
                                    size=qty, reason=f"[风控] {reason}")]
        return []

    def _after_buy(self, run: RunInstance, symbol: str, qty: int,
                   price: float) -> None:
        gate = self._gate(run)
        gate.record_signal(symbol, price * qty)
        self._save_gate(run, gate)

    def _after_sell(self, run: RunInstance, symbol: str,
                    intent: TradeIntent) -> None:
        gate = self._gate(run)
        if int(run.positions.get(symbol, 0)) <= 0:
            gate.remove_position(symbol)
        reason = intent.reason or ""
        if "止盈" in reason or "目标" in reason:
            gate.record_win()
        elif "止损" in reason or "最大亏损" in reason or "回撤" in reason:
            gate.record_stop_loss()
        self._save_gate(run, gate)

    # --- 运行时与持仓 ---------------------------------------------------------

    async def _runtime_for(self, run: RunInstance, symbol: str, code: str,
                           strategy: Any) -> StrategyRuntime:
        key = (run.id, symbol)
        runtime = self._runtimes.get(key)
        if runtime is not None:
            if runtime.error is None:
                return runtime
            self._drop_runtime(run.id, symbol)
        cash, qty, avg_cost = await self._seed_account(run, symbol)
        factory = make_strategy_factory(strategy.code)
        runtime = StrategyRuntime(
            factory, symbol=code, initial_cash=cash,
            position_qty=qty, position_price=avg_cost)
        self._runtimes[key] = runtime
        return runtime

    def _paper_for(self, run: RunInstance) -> PaperTradingAccount:
        """本 run 归属的模拟盘账本。没有账本集合（单测/旧调用）时退回全局账本。"""
        book = getattr(self, "paper_book", None)
        if book is None:
            return self.paper
        scope = getattr(run, "owner_scope", "") or "GUEST"
        oid = getattr(run, "owner_id", "") or ""
        if owner_key_for(scope, oid) == "GUEST":
            return self.paper
        return book.get(scope, oid)

    def _account_for(self, run: RunInstance):
        """运行实例绑定的执行账户；0/未配置/单测时返回 None。"""
        slot = int(getattr(run, "account_slot", 0) or 0)
        accounts = getattr(self, "accounts", None)
        if slot <= 0 or accounts is None:
            return None
        try:
            return accounts.get(slot)
        except Exception:  # noqa: BLE001 - 账户读取失败不阻断交易
            return None

    def _fee_profile_for(self, run: RunInstance):
        """本 run 的费率：优先账户配置，其次账本默认口径。"""
        account = self._account_for(run)
        if account is not None and hasattr(account, "fee_profile"):
            return account.fee_profile()
        return self._paper_for(run).fee_profile()

    async def _live_reserved(self, *, channel: str, owner_scope: str,
                             owner_id: str, account_slot: int,
                             exclude_strategy_id: str = "") -> tuple[float, int]:
        """其他在跑实盘实例已预留的未投入额度（同券商账户口径）。

        券商可用资金只反映"已成交"占用，不包含其他实例尚未投出的承诺额度。
        预留额 = ``max(0, 实例本金 − 已投入成本)``，与 ``_remaining_capital`` 同口径；
        已投入部分已经体现在券商可用资金里，不能重复扣。

        归属按 owner + 通道 + 账户位一起判定：不同通道/账户是各自的资金池，
        互相扣减会让另一账户的实例被无故拒绝。同策略的旧实例排除在外——它会先
        命中「已在运行中」的重复启动校验，不该被资金预留错误抢先报错。
        """
        scope = (owner_scope or "GUEST").strip().upper()
        oid = str(owner_id or "").strip()
        slot = int(account_slot or 0)
        reserved = 0.0
        holders = 0
        for other in self.store.list(status="running"):
            if other.mode != "live" or other.channel != channel:
                continue
            if (other.owner_scope or "GUEST").strip().upper() != scope:
                continue
            if str(other.owner_id or "").strip() != oid:
                continue
            if int(other.account_slot or 0) != slot:
                continue
            if exclude_strategy_id and other.strategy_id == exclude_strategy_id:
                continue
            reserved += max(0.0, float(other.capital)
                            - await self._invested_cost(other))
            holders += 1
        return reserved, holders

    async def _invested_cost(self, run: RunInstance,
                             paper: dict[str, Any] | None = None) -> float:
        """本 run 已投入的持仓成本。

        实盘持仓成本只认 run.position_meta（成交回写），不能拿模拟账本里的同
        标的仓位顶替：用户可能同时跑模拟盘，两边的数量和成本毫无关系。
        """
        invested = 0.0
        needs_paper = run.mode != "live" and paper is None
        snapshot = await self._paper_state(run) if needs_paper else (paper or {})
        positions = dict(snapshot.get("positions") or {})
        for symbol, qty in (run.positions or {}).items():
            qty = int(qty)
            if qty <= 0:
                continue
            if run.mode == "live":
                meta = (run.position_meta or {}).get(symbol) or {}
                invested += float(qty) * float(meta.get("avg_cost") or 0)
                continue
            pos = positions.get(symbol)
            if pos is None:
                meta = (run.position_meta or {}).get(symbol) or {}
                invested += float(qty) * float(meta.get("avg_cost") or 0)
            else:
                invested += float(min(qty, int(pos.get("qty") or 0))) \
                    * float(pos.get("avg_cost") or 0)
        return invested

    async def _remaining_capital(self, run: RunInstance,
                                 paper: dict[str, Any] | None = None) -> float:
        """本 run 还剩多少本金没投出去（持仓成本口径）。

        历史缺陷：预算恒为 ``capital / len(symbols)``，而 symbols 会随自动选股
        逐日扩容，每加一只标的都从「同一份本金」里再切一块 → 累计建仓可到本金的
        140%（实测 200,000 建仓 272,626）。这里按已投入成本扣减，兜住总量。
        """
        return max(0.0, float(run.capital) - await self._invested_cost(run, paper))

    def _symbol_budget(self, run: RunInstance) -> float:
        """单标的可用预算：策略实例与执行层共用同一口径，避免实例里是全仓。"""
        return max(0.0, float(run.capital) / max(len(run.symbols), 1))

    def _new_client_order_id(self, run: RunInstance, code: str) -> str:
        # 必须包含标的信息与随机串：同一秒多标的下单不能撞 id
        return f"qd-{run.id}-{code}-{uuid.uuid4().hex[:10]}"

    async def _seed_account(self, run: RunInstance,
                            symbol: str) -> tuple[float, int, float]:
        """把 run 的真实资金/持仓注入策略实例，避免策略从空仓、虚拟现金起步。

        预算口径与执行层一致：还要扣掉本 run 已投入的本金，否则策略按
        ``capital/标的数`` 算仓位，执行层却按剩余本金砍单，实例内外的持仓会对不上。
        注意 **不能给 0**：backtrader 用 0 现金跑策略会在 broker 里除零
        （实盘复现：本金已投满的标的全部报「策略运行时异常 float division by zero」）。
        留 1,000 元象征性现金即可，真正下单仍被 ``_exec_buy`` 的剩余本金约束拦住。
        """
        paper = await self._paper_state(run) if run.mode == "sim" else {}
        budget = min(self._symbol_budget(run),
                     await self._remaining_capital(run, paper))
        budget = max(budget, _MIN_RUNTIME_CASH)
        if run.mode == "sim":
            pos = (paper.get("positions") or {}).get(symbol)
            # 只注入本 run 自己的份额：同一本账可能被多个 run 共用（GUEST），
            # 把账本全量持仓灌给单个 run 会让它误以为能卖别人的仓。
            run_qty = int(run.positions.get(symbol, 0))
            if pos is None or run_qty <= 0:
                return (budget, 0, 0.0)
            return (budget, min(run_qty, int(pos.get("qty") or 0)),
                    float(pos.get("avg_cost") or 0.0))
        meta = run.position_meta.get(symbol) or {}
        return (budget,
                int(run.positions.get(symbol, 0)),
                float(meta.get("avg_cost") or 0.0))

    def _drop_runtime(self, run_id: str, symbol: str) -> None:
        runtime = self._runtimes.pop((run_id, symbol), None)
        if runtime is not None:
            runtime.stop()

    def _stop_runtimes(self, run_id: str) -> None:
        for key in [k for k in self._runtimes if k[0] == run_id]:
            runtime = self._runtimes.pop(key)
            runtime.stop()

    async def _sync_from_paper(self, run: RunInstance, symbol: str,
                               side: str = "", qty: int = 0) -> None:
        """模拟盘成交后把**本 run 自己的**持仓变化同步回 run。

        注意不能用账本的 ``pos.qty``：GUEST 账本可能被多个 run 共用，账本里是
        所有 run 的合计持仓，直接覆盖会把别的 run 的仓算进本 run（卖出时会越权
        平别人的仓、还会虚增已投入本金）。
        """
        positions = dict(run.positions)
        meta = {k: dict(v) for k, v in run.position_meta.items()}
        paper = await self._paper_state(run)
        pos = (paper.get("positions") or {}).get(symbol)
        if side and qty:
            old = int(positions.get(symbol, 0))
            new_qty = old + int(qty) if side == "buy" else max(0, old - int(qty))
        else:
            # 兼容旧调用：没有成交上下文时按「本 run 份额」与账本取小
            new_qty = min(int(positions.get(symbol, 0)),
                          int(pos.get("qty") or 0) if pos else 0)
        if pos is not None and new_qty > 0:
            positions[symbol] = new_qty
            meta[symbol] = {
                "avg_cost": float(pos.get("avg_cost") or 0),
                "high": float(pos.get("highest_price") or 0),
                "opened_at": (meta.get(symbol) or {}).get("opened_at")
                or pos.get("opened_at") or _now_iso(),
            }
        else:
            positions.pop(symbol, None)
            meta.pop(symbol, None)
        run.positions = positions
        run.position_meta = meta
        self.store.save_positions(run.id, positions)
        self.store.save_position_meta(run.id, meta)

    def _apply_fill(self, run: RunInstance, symbol: str, side: str,
                    qty: int, price: float) -> None:
        """实盘成交后维护持仓数量与成本/最高价（止损止盈规则依赖）。"""
        positions = dict(run.positions)
        meta = {k: dict(v) for k, v in run.position_meta.items()}
        entry = meta.get(symbol) or {}
        if side == "buy":
            old_qty = int(positions.get(symbol, 0))
            new_qty = old_qty + int(qty)
            old_avg = float(entry.get("avg_cost") or price)
            avg = ((old_avg * old_qty) + price * qty) / new_qty if new_qty > 0 else price
            meta[symbol] = {
                "avg_cost": avg,
                "high": max(float(entry.get("high") or price), price),
                "opened_at": entry.get("opened_at") or _now_iso(),
            }
            positions[symbol] = new_qty
        else:
            left = max(0, int(positions.get(symbol, 0)) - int(qty))
            if left > 0:
                positions[symbol] = left
                if entry:
                    entry["high"] = max(float(entry.get("high") or price), price)
                    meta[symbol] = entry
            else:
                positions.pop(symbol, None)
                meta.pop(symbol, None)
        run.positions = positions
        run.position_meta = meta
        self.store.save_positions(run.id, positions)
        self.store.save_position_meta(run.id, meta)

    # --- 实盘委托对账 ---------------------------------------------------------

    async def _reconcile_orders(self, run: RunInstance) -> None:
        """查成交回报；只有确认成交才更新持仓/成本/建议。"""
        orders = self.store.list_open_orders(run.id)
        if not orders:
            return
        filled = await self._io("orders", {
            "channel": run.channel, "kind": "filled"})
        active = await self._io("orders", {
            "channel": run.channel, "kind": "active"})
        filled_rows = list(filled.get("rows") or [])
        active_rows = list(active.get("rows") or [])

        for order in orders:
            coid = order["client_order_id"]
            detail = order.get("detail") or {}
            needles = [coid]
            entrust = str(detail.get("entrustNo") or "")
            if entrust:
                needles.append(entrust)

            def matches(row: dict, needles: list[str] = needles) -> bool:
                text = _row_text(row)
                return any(n and n in text for n in needles)

            frows = [row for row in filled_rows if matches(row)]
            if frows:
                status, filled_qty, fill_price = _fill_info(frows, order)
                if status == "rejected":
                    self._reject_order(run, order, "柜台废单/撤单")
                elif filled_qty > int(order["applied_qty"]):
                    await self._apply_order_fill(
                        run, order, filled_qty, fill_price)
                continue

            arows = [row for row in active_rows if matches(row)]
            if arows:
                if _rows_rejected(arows):
                    self._reject_order(run, order, "柜台废单/撤单")
                continue

            age = _age_seconds(order.get("created_at"))
            if age is not None and age > _ORDER_STALE_SECS:
                self.store.update_order(
                    coid, status="expired",
                    detail={**detail, "note": "超时未确认成交，请人工核对"})
                self.store.add_event(
                    run.id, "error", symbol=order["symbol"],
                    side=order["side"], qty=order["qty"],
                    price=order["price"],
                    detail={"event": "order_expired",
                            "clientOrderId": coid,
                            "signalDate": order["signal_date"],
                            "reason": "委托超时未确认成交，请人工核对"})
                self._drop_runtime(run.id, order["symbol"])

    async def _apply_order_fill(self, run: RunInstance, order: dict,
                                filled_qty: int, fill_price: float) -> None:
        delta = int(filled_qty) - int(order["applied_qty"])
        if delta <= 0:
            return
        symbol = order["symbol"]
        side = order["side"]
        price = float(fill_price or order["price"])
        self._apply_fill(run, symbol, side, delta, price)
        intent = TradeIntent(side=side, date=order["signal_date"],
                             price=price, size=delta, reason="实盘成交")
        if side == "buy":
            self._after_buy(run, symbol, delta, price)
        else:
            self._after_sell(run, symbol, intent)
        applied = int(order["applied_qty"]) + delta
        status = "filled" if applied >= int(order["qty"]) else "partial"
        self.store.update_order(
            order["client_order_id"], status=status,
            filled_qty=int(filled_qty), applied_qty=applied)
        self.store.add_event(
            run.id, "signal", symbol=symbol, side=side, qty=delta,
            price=price,
            detail={"signalDate": order["signal_date"],
                    "execution": "filled",
                    "clientOrderId": order["client_order_id"],
                    "marketSource": run.channel})
        await self._record_signal_ledger(
            run, order.get("market") or "USHA", symbol, intent,
            {"qty": delta, "detail": f"{run.channel} 成交 {delta} 股"},
            False)
        # 实例内部成交价/数量只是近似，成交后丢弃，下个 tick 用真实持仓重建
        self._drop_runtime(run.id, symbol)

    def _reject_order(self, run: RunInstance, order: dict,
                      reason: str) -> None:
        self.store.update_order(
            order["client_order_id"], status="rejected",
            detail={**(order.get("detail") or {}), "note": reason})
        self.store.add_event(
            run.id, "error", symbol=order["symbol"], side=order["side"],
            qty=order["qty"], price=order["price"],
            detail={"event": "order_rejected",
                    "clientOrderId": order["client_order_id"],
                    "signalDate": order["signal_date"],
                    "reason": reason})
        self._drop_runtime(run.id, order["symbol"])

    # --- 风险闸门 -------------------------------------------------------------

    def _init_risk_gate(self, run: RunInstance, strategy: Any) -> None:
        config = _risk_config_from_params(getattr(strategy, "params", None))
        gate = StrategyRiskGate(config)
        self._risk_gates[run.id] = gate
        run.risk_state = _gate_state(config, gate)

    def _gate(self, run: RunInstance) -> StrategyRiskGate:
        gate = self._risk_gates.get(run.id)
        if gate is not None:
            return gate
        raw = run.risk_state if isinstance(run.risk_state, dict) else {}
        gate = StrategyRiskGate(_risk_config_from_dict(raw.get("config")))
        gate.restore_state(raw.get("state"))
        self._risk_gates[run.id] = gate
        return gate

    def _save_gate(self, run: RunInstance,
                   gate: StrategyRiskGate) -> None:
        state = _gate_state(gate.config, gate)
        run.risk_state = state
        self.store.save_risk_state(run.id, state)

    async def _run_equity(self, run: RunInstance, symbol: str,
                          price: float) -> float:
        if run.mode == "sim":
            return float(await self._io("paper_total", {
                "run": brief_run(run), "prices": {symbol: price}}))
        equity = float(run.capital)
        for held, qty in run.positions.items():
            if held == symbol:
                equity += float(qty) * price
            else:
                meta = run.position_meta.get(held) or {}
                equity += float(qty) * float(meta.get("avg_cost") or 0)
        return equity

    def _bar_context(self, klines: list[dict[str, Any]],
                     target_date: str) -> dict[str, Any]:
        """给交易规则提供 prev_close / suspended 等字段。"""
        rows = sorted(klines, key=lambda r: str(
            r.get("date") or r.get("day") or r.get("time") or ""))
        target = str(target_date or "")[:10]
        idx = -1
        for i, row in enumerate(rows):
            day = str(row.get("date") or row.get("day")
                      or row.get("time") or "")[:10]
            if day == target:
                idx = i
                break
        if idx < 0:
            row = rows[-1] if rows else {}
            idx = len(rows) - 1
        else:
            row = rows[idx]
        context = dict(row)
        prev_close = 0.0
        if idx > 0:
            prev_close = _to_float(rows[idx - 1].get("close"))
        if prev_close <= 0:
            prev_close = _to_float(row.get("prev_close"))
        if prev_close > 0:
            context["prev_close"] = prev_close
        volume = row.get("volume")
        if volume is not None and _to_float(volume) <= 0:
            context["suspended"] = True
        return context

    async def channel_readiness(self, channel: str) -> dict[str, Any]:
        """PreGate 探测通道就绪状态（fail-closed：探测失败视为未就绪）。"""
        result = await self._io("probe", {"channel": channel})
        if not result.get("registered"):
            return {"ready": False, "reason": f"通道 {channel} 未注册"}
        if result.get("error"):
            return {"ready": False, "reason": f"通道探测异常：{result['error']}"}
        if result.get("live_allowed") and result.get("status") == "ready":
            return {"ready": True, "reason": ""}
        return {"ready": False,
                "reason": result.get("block_reason")
                          or f"status={result.get('status') or 'unknown'}"}

    async def _live_funds(self, channel: str) -> tuple[float | None, str]:
        """回读实盘可用资金（券商端为准），返回 ``(金额, 数据来源)``。

        - fqgate：``/v2/trade/summary`` 的 ``availableAmount``（额度不足/未登录时为 None）
        - guling：受控端 ``balance`` 的 ``available_cash``/``cash``

        读不到时返回 ``(None, 原因)``，由调用方决定是 fail-closed 还是回退手填额度。
        """
        try:
            if channel == "fqgate":
                result = await self._io("summary", {"channel": channel})
                if not result.get("ok"):
                    return None, (result.get("message") or "summary 调用失败")
                data = result.get("data") or {}
                cash = data.get("availableAmount")
                if isinstance(cash, (int, float)):
                    return float(cash), "fqgate.summary.availableAmount"
                return None, "summary 未返回 availableAmount（交易端未登录？）"
            if channel == "guling":
                result = await self._io("balance", {"channel": channel})
                if not result.get("ok"):
                    return None, (result.get("message") or "受控端 balance 调用失败")
                data = result.get("data") or {}
                cash = data.get("available_cash") or data.get("cash")
                if isinstance(cash, (int, float)):
                    return float(cash), "guling.balance"
                return None, "balance 未返回可用资金"
        except Exception as exc:  # noqa: BLE001
            return None, f"资金回读异常：{exc}"
        return None, f"通道 {channel} 不支持资金回读"

    async def _sync_strategy_status(self, run: RunInstance,
                                    action: str) -> None:
        """把运行启停联动到策略库状态机（尽力而为，失败只记事件）。"""
        try:
            strategy = await self.strategy_service.get(run.strategy_id)
            if strategy is None:
                return
            if action == "start":
                target = "simulating" if run.mode == "sim" else "live"
                if strategy.status == target:
                    return
                # 链式迁移到目标状态（状态机要求：stopped→draft→verified→
                # simulating→live，不能跳步）
                if strategy.status == "stopped":
                    await self.strategy_service.transition_status(
                        strategy.id, "draft")
                    strategy = (await self.strategy_service.get(run.strategy_id)
                                or strategy)
                if strategy.status == "draft":
                    await self.strategy_service.transition_status(
                        strategy.id, "verified")
                    strategy = (await self.strategy_service.get(run.strategy_id)
                                or strategy)
                if run.mode == "live" and strategy.status == "verified":
                    # 实盘前必须先过模拟（verified→simulating→live）
                    await self.strategy_service.transition_status(
                        strategy.id, "simulating")
                await self.strategy_service.transition_status(
                    strategy.id, target)
            else:  # stop
                if strategy.status in ("simulating", "live"):
                    await self.strategy_service.transition_status(
                        strategy.id, "stopped")
        except StrategyStateError as exc:
            self.store.add_event(run.id, "info",
                                 detail={"event": "strategy_status_skip",
                                         "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            logger.debug("策略状态联动失败（run=%s）：%s", run.id, exc)

    @staticmethod
    def _normalize_symbols(symbols: list[str]) -> list[str]:
        out: list[str] = []
        for s in symbols or []:
            for piece in str(s).replace("，", ",").split(","):
                p = piece.strip().upper()
                if p and p not in out:
                    out.append(p)
        return out

    @staticmethod
    def _strategy_symbols(strategy: Any) -> list[str]:
        """从策略参数/假设里取自带标的；仅供前端预填，引擎启动时不再回退到它。"""
        params = getattr(strategy, "params", None) or {}
        if not isinstance(params, dict):
            return []
        assumptions = params.get("assumptions")
        candidates: list[Any] = []
        if isinstance(assumptions, dict):
            candidates.append(assumptions.get("symbol"))
        candidates.extend([params.get("symbol"), params.get("code")])
        for raw in candidates:
            if not raw:
                continue
            found = RunManager._normalize_symbols([str(raw)])
            if found:
                return found
        return []

    @staticmethod
    def _last_price(klines: list[dict[str, Any]]) -> float:
        row = klines[-1] if klines else {}
        for key in ("close", "收盘", "price", "c"):
            try:
                v = float(row.get(key) or 0)
                if v > 0:
                    return v
            except (TypeError, ValueError):
                continue
        return 0.0
