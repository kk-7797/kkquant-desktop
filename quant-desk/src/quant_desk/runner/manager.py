"""策略运行管理器：单机模式「运行策略」的引擎侧核心。

一个 Run = 一个 asyncio 任务，交易时段内按固定间隔：
拉 K 线 → 推给常驻策略实例（只处理新增 bar，同 bar 捕获买卖意图）
→ 风控前置（A 股规则 / 主动止损止盈 / 策略级额度）→ 执行
（sim=模拟盘账本 / live= fqgate·guling 通道，fail-closed）。

实盘通道白名单：仅 fqgate 与 guling（用户口径：FQGate 与 guling-trader-main）。
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Any

from ..backtest.engine import BacktestUnavailable
from ..clients.market import MarketService, MarketUnavailable
from ..monitor.engine import is_trading_hours
from ..paper_trading import PaperTradingAccount
from ..risk.exit_rules import evaluate_rule
from ..strategy.loader import make_strategy_factory
from ..strategy.service import StrategyService, StrategyStateError
from ..strategy_risk import StrategyRiskConfig, StrategyRiskGate
from ..trading.channel_registry import ChannelRegistry
from .probe import SignalProbeError, StrategyRuntime, TradeIntent
from .store import RunInstance, RunStore

__all__ = ["RunManager", "LIVE_CHANNELS"]

logger = logging.getLogger(__name__)

# 实盘通道白名单（用户口径：FQGate + guling-trader-main）
LIVE_CHANNELS = frozenset({"fqgate", "guling"})

# 非交易时段的休眠间隔（秒）——到点后只做轻量判断，不拉行情
_OFFLINE_SLEEP_SECS = 120
# 预热 K 线根数：覆盖常见指标最长周期（60/120），留足预热
_WINDOW_BARS = 200


def _split_symbol(symbol: str) -> tuple[str, str] | None:
    """标的统一写法 → (market, code)。与 app._split_symbol 同规则。"""
    s = (symbol or "").strip().upper()
    if len(s) > 6 and s[:4] in ("USHA", "USZA", "USHB", "USZB"):
        return s[:4], s[4:]
    if s.isdigit() and len(s) == 6:
        return ("USHA" if s[0] in ("5", "6", "9") else "USZA"), s
    return None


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
                 risk_control: Any = None) -> None:
        self.store = store
        self.strategy_service = strategy_service
        self.market = market
        self.paper = paper_account
        self.fqgate_trade = fqgate_trade
        self.trader = trader
        self.registry = registry
        self.rewards = rewards
        self.trading_rules = trading_rules
        self.risk_control = risk_control
        self._tasks: dict[str, asyncio.Task] = {}
        # (run_id, symbol) → 常驻策略实例
        self._runtimes: dict[tuple[str, str], StrategyRuntime] = {}
        # run_id → 策略级风控闸门（状态随 run 持久化）
        self._risk_gates: dict[str, StrategyRiskGate] = {}

    # --- 生命周期 -------------------------------------------------------------

    async def recover(self) -> int:
        """引擎重启后恢复 running 状态的运行实例。返回恢复数量。"""
        recovered = 0
        for run in self.store.list(status="running"):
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
            try:
                task.cancel()
            except RuntimeError:
                pass  # 事件循环已关闭（进程退出/测试收尾场景）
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
        if mode not in ("sim", "live"):
            raise ValueError("运行模式只支持 sim（模拟）或 live（实盘）")
        clean_symbols = self._normalize_symbols(symbols)
        symbols_source = "user"
        if not clean_symbols:
            # 留空 = 由策略自带标的（策略参数/假设里的 symbol）；再空就明确拒绝，
            # 不替用户猜一个标的
            clean_symbols = self._strategy_symbols(strategy)
            symbols_source = "strategy" if clean_symbols else "none"
        bad = [s for s in clean_symbols if _split_symbol(s) is None]
        if bad:
            raise ValueError(
                f"无效标的代码：{', '.join(bad)}（示例：600000 或 USHA600000）")
        if not clean_symbols:
            raise ValueError("策略未自带标的，请在启动时填写标的（如 600000）")

        if mode == "live":
            channel = (channel or "").strip().lower()
            if channel not in LIVE_CHANNELS:
                raise ValueError(
                    f"实盘通道只支持 {'、'.join(sorted(LIVE_CHANNELS))}（当前：{channel or '未选择'}）")
            gate = await self._channel_readiness(channel)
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
                capital = synced_cash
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
            # 不再对 sim 做 1 万下限：前端输入什么就落什么（0 已在上面拒绝）
            capital=float(capital),
            tick_interval=max(int(tick_interval), 15),
            status="running",
            owner_scope=owner_scope,
            owner_id=owner_id,
            account_slot=int(account_slot or 0),
        )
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
        self.store.delete(run_id)

    async def manual_tick(self, run_id: str) -> dict[str, Any]:
        """手动触发一次 tick（不受交易时段限制，用于演示与验证链路）。"""
        run = self.store.get(run_id)
        if run is None:
            raise ValueError(f"运行实例 {run_id} 不存在")
        if run.status != "running":
            raise ValueError("实例已停止，无法执行 tick")
        return await self._tick(run, manual=True)

    # --- 内部实现 -------------------------------------------------------------

    def _launch(self, run: RunInstance) -> None:
        old = self._tasks.get(run.id)
        if old and not old.done():
            return
        self._tasks[run.id] = asyncio.create_task(self._loop(run.id))

    async def _loop(self, run_id: str) -> None:
        """tick 主循环：交易时段内按 tick_interval 执行，时段外长休眠。"""
        while True:
            try:
                run = self.store.get(run_id)
                if run is None or run.status != "running":
                    return
                if is_trading_hours(datetime.now()):
                    try:
                        await self._tick(run)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("运行实例 %s tick 失败：%s", run_id, exc)
                        self.store.update_status(run_id, "running",
                                                 f"最近 tick 失败：{exc}")
                        self.store.add_event(run_id, "error",
                                             detail={"event": "tick_failed",
                                                     "error": str(exc)})
                    await asyncio.sleep(run.tick_interval)
                else:
                    await asyncio.sleep(_OFFLINE_SLEEP_SECS)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 循环本身不允许死
                logger.exception("运行实例 %s 循环异常：%s", run_id, exc)
                await asyncio.sleep(_OFFLINE_SLEEP_SECS)

    async def _tick(self, run: RunInstance, *, manual: bool = False) -> dict[str, Any]:
        executed: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for symbol in run.symbols:
            parts = _split_symbol(symbol)
            if parts is None:
                skipped.append({"symbol": symbol, "reason": "标的格式无法识别"})
                continue
            market_name, code = parts
            try:
                source, klines = await self.market.klines(
                    market_name, code, count=_WINDOW_BARS, interval="day")
            except MarketUnavailable as exc:
                skipped.append({"symbol": symbol, "reason": f"行情不可用：{exc}"})
                continue
            except Exception as exc:  # noqa: BLE001
                skipped.append({"symbol": symbol, "reason": f"行情异常：{exc}"})
                continue

            # 实盘绝不允许用离线样例行情生成信号（PA-02：不许伪装成真实行情）
            if source == "offline_sample" and run.mode == "live":
                skipped.append({"symbol": symbol,
                                "reason": "行情不可用（仅离线样例），实盘 tick 拒绝执行"})
                continue

            try:
                strategy = await self.strategy_service.get(run.strategy_id)
                if strategy is None:
                    raise SignalProbeError("策略已被删除，运行实例失效")
                runtime = self._runtime_for(run, symbol, code, strategy)
                intents = await asyncio.to_thread(runtime.push, klines)
            except (SignalProbeError, BacktestUnavailable) as exc:
                self._drop_runtime(run.id, symbol)
                skipped.append({"symbol": symbol, "reason": str(exc)})
                continue
            except Exception as exc:  # noqa: BLE001
                self._drop_runtime(run.id, symbol)
                skipped.append({"symbol": symbol, "reason": f"信号探测失败：{exc}"})
                continue

            # 主动止损/止盈优先于策略信号；命中后本 bar 不再处理策略买入
            pending: list[tuple[TradeIntent, bool]] = [
                (intent, True) for intent in
                self._risk_exits(run, symbol, klines)
            ]
            pending.extend((intent, False) for intent in intents
                           if intent.side in ("buy", "sell"))
            if not pending:
                continue

            failed_strategy = False
            risk_blocked = False
            for intent, is_risk_exit in pending:
                if not manual and not is_risk_exit:
                    seen = self.store.latest_signal_date(run.id, symbol)
                    if seen == intent.date:
                        continue  # 同一根 K 线只执行一次（防重启/重复推送）
                outcome = await self._execute(run, symbol, code, intent, klines)
                if outcome["ok"]:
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
                                "detail": outcome.get("detail", "")})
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

        if executed or skipped:
            self.store.mark_tick(run.id)

        # 跳过原因必须可见：自动 tick 时只有「已执行 N 次」，用户不知道为何没动作
        reason = "；".join(
            str(s.get("reason") or "").strip() for s in skipped if s.get("reason"))
        if reason:
            self.store.update_status(run.id, "running", reason)
            # 只在原因变化时落事件，避免每个 tick 一条重复记录
            if reason != (run.last_error or ""):
                self.store.add_event(
                    run.id, "info",
                    detail={"event": "tick_skipped", "items": skipped})
        elif run.last_error:
            self.store.update_status(run.id, "running", "")
        return {"executed": executed, "skipped": skipped}

    async def _execute(self, run: RunInstance, symbol: str, code: str,
                       intent: TradeIntent,
                       klines: list[dict[str, Any]]) -> dict[str, Any]:
        """把一个买卖意图经过风控后落到 sim 账本或 live 通道。"""
        price = float(intent.price or self._last_price(klines))
        if price <= 0:
            return {"ok": False, "reason": f"最新价异常（{price}），跳过执行"}
        bar = self._bar_context(klines, intent.date)
        if intent.side == "buy":
            return await self._exec_buy(run, symbol, code, price, intent, bar)
        if intent.side == "sell":
            return await self._exec_sell(run, symbol, code, price, intent, bar)
        return {"ok": False, "reason": f"未知信号方向 {intent.side}"}

    async def _exec_buy(self, run: RunInstance, symbol: str, code: str,
                        price: float, intent: TradeIntent,
                        bar: dict[str, Any]) -> dict[str, Any]:
        if run.mode == "sim":
            max_qty = _lot_size(self.paper.cash, price)
            qty = _desired_qty(intent, max_qty)
            if qty <= 0:
                return {"ok": False, "reason": f"模拟盘资金不足（现金 {self.paper.cash:.0f}）"}
            ok, reason = self._pre_buy(run, symbol, code, price, qty, bar)
            if not ok:
                return {"ok": False, "reason": reason}
            result = self.paper.buy(symbol, qty, price)
            if not result.get("ok"):
                return {"ok": False, "reason": f"模拟盘买入失败：{result.get('reason')}"}
            self._sync_from_paper(run, symbol)
            self._after_buy(run, symbol, qty, price)
            return {"ok": True, "qty": qty, "detail": f"模拟盘买入 {symbol} x{qty} @ {price:.2f}"}

        # 每个标的均分运行资金：否则 N 个标的各按 capital×95% 下单会超配 N 倍
        budget = run.capital / max(len(run.symbols), 1)
        # 常驻实例已能看到本 run 持仓，重复买入也在这里兜底忽略
        if int(run.positions.get(symbol, 0)) > 0:
            return {"ok": False,
                    "reason": f"本 run 已持有 {symbol}，忽略重复买入信号"}
        max_qty = _lot_size(budget, price)
        qty = _desired_qty(intent, max_qty)
        if qty <= 0:
            return {"ok": False, "reason": f"单标的可用资金不足（{budget:.0f}）"}
        ok, reason = self._pre_buy(run, symbol, code, price, qty, bar)
        if not ok:
            return {"ok": False, "reason": reason}
        gate = await self._channel_readiness(run.channel)
        if not gate["ready"]:
            return {"ok": False, "reason": f"通道 {run.channel} 未就绪：{gate['reason']}"}
        client = self.fqgate_trade if run.channel == "fqgate" else self.trader
        res = await client.buy(
            stock_no=code, amount=qty, price=round(price, 2),
            order_type="LIMIT",
            client_order_id=f"qd-run-{run.id}-{datetime.now():%Y%m%d%H%M%S}")
        if not getattr(res, "ok", False):
            reason = getattr(res, "error", None) or getattr(res, "message", "") or "通道拒绝"
            return {"ok": False, "reason": f"{run.channel} 买入失败：{reason}"}
        self._apply_fill(run, symbol, "buy", qty, price)
        self._after_buy(run, symbol, qty, price)
        return {"ok": True, "qty": qty,
                "detail": f"{run.channel} 买入 {code} x{qty} @ {price:.2f}"}

    async def _exec_sell(self, run: RunInstance, symbol: str, code: str,
                         price: float, intent: TradeIntent,
                         bar: dict[str, Any]) -> dict[str, Any]:
        if run.mode == "sim":
            pos = self.paper.positions.get(symbol)
            if pos is None or pos.qty <= 0:
                return {"ok": False, "reason": f"模拟盘未持有 {symbol}"}
            run_qty = int(run.positions.get(symbol, pos.qty))
            qty = min(_desired_sell_qty(intent, run_qty), run_qty)
            qty = min(qty, pos.available_qty)
            if qty <= 0:
                return {"ok": False,
                        "reason": f"模拟盘无可用持仓（{symbol}，T+1 或未持仓）"}
            check = self._check_sell(code, price, qty, bar,
                                     available=pos.available_qty)
            if not check[0]:
                return {"ok": False, "reason": check[1]}
            result = self.paper.sell(symbol, qty, price)
            if not result.get("ok"):
                return {"ok": False, "reason": f"模拟盘卖出失败：{result.get('reason')}"}
            self._sync_from_paper(run, symbol)
            self._after_sell(run, symbol, intent)
            return {"ok": True, "qty": qty, "detail": f"模拟盘卖出 {symbol} x{qty} @ {price:.2f}"}

        held = int(run.positions.get(symbol, 0))
        if held <= 0:
            return {"ok": False,
                    "reason": f"本运行实例未持有 {symbol}（卖出以本 run 成交为准），跳过"}
        qty = min(_desired_sell_qty(intent, held), held)
        check = self._check_sell(code, price, qty, bar, available=held)
        if not check[0]:
            return {"ok": False, "reason": check[1]}
        gate = await self._channel_readiness(run.channel)
        if not gate["ready"]:
            return {"ok": False, "reason": f"通道 {run.channel} 未就绪：{gate['reason']}"}
        client = self.fqgate_trade if run.channel == "fqgate" else self.trader
        res = await client.sell(
            stock_no=code, amount=qty, price=round(price, 2),
            order_type="LIMIT",
            client_order_id=f"qd-run-{run.id}-{datetime.now():%Y%m%d%H%M%S}")
        if not getattr(res, "ok", False):
            reason = getattr(res, "error", None) or getattr(res, "message", "") or "通道拒绝"
            return {"ok": False, "reason": f"{run.channel} 卖出失败：{reason}"}
        self._apply_fill(run, symbol, "sell", qty, price)
        self._after_sell(run, symbol, intent)
        return {"ok": True, "qty": qty,
                "detail": f"{run.channel} 卖出 {code} x{qty} @ {price:.2f}"}

    # --- 风控与状态同步 -------------------------------------------------------

    def _pre_buy(self, run: RunInstance, symbol: str, code: str,
                 price: float, qty: int,
                 bar: dict[str, Any]) -> tuple[bool, str]:
        rules = self.trading_rules
        if rules is not None:
            result = rules.can_buy(code, price, qty, bar=bar)
            if not result.ok:
                return False, f"交易规则拦截：{result.reason}"
        gate = self._gate(run)
        value = price * qty
        result = gate.check_signal(
            symbol, value, self._run_equity(run, symbol, price))
        if not result.ok:
            return False, f"策略风控拦截：{result.reason}"
        return True, ""

    def _check_sell(self, code: str, price: float, qty: int,
                    bar: dict[str, Any],
                    *,
                    available: int) -> tuple[bool, str]:
        rules = self.trading_rules
        if rules is None:
            return True, ""
        result = rules.can_sell(code, price, qty,
                                position={"available_qty": available}, bar=bar)
        if not result.ok:
            return False, f"交易规则拦截：{result.reason}"
        return True, ""

    def _risk_exits(self, run: RunInstance, symbol: str,
                    klines: list[dict[str, Any]]) -> list[TradeIntent]:
        """按已启用的退出规则扫描本 run 持仓，命中则强制卖出。"""
        service = self.risk_control
        if service is None or not getattr(service, "enabled", False):
            return []
        rules = [r for r in (getattr(service, "rules", None) or [])
                 if getattr(r, "enabled", True)]
        if not rules:
            return []

        if run.mode == "sim":
            pos = self.paper.positions.get(symbol)
            if pos is None or pos.qty <= 0:
                return []
            qty = int(pos.qty)
            avg_cost = float(pos.avg_cost or 0)
            highest = float(pos.highest_price or 0)
            opened_at = pos.opened_at
        else:
            qty = int(run.positions.get(symbol, 0))
            meta = run.position_meta.get(symbol) or {}
            avg_cost = float(meta.get("avg_cost") or 0)
            highest = float(meta.get("high") or 0)
            opened_at = str(meta.get("opened_at") or "")
        if qty <= 0 or avg_cost <= 0:
            return []

        price = self._last_price(klines)
        holding = _holding_minutes(opened_at)
        for rule in sorted(rules, key=lambda r: getattr(r, "priority", 50)):
            reason = evaluate_rule(
                rule, avg_cost=avg_cost, last_price=price, qty=qty,
                highest_price=highest, holding_minutes=holding,
                now=datetime.now())
            if reason:
                date = str((klines[-1].get("date") or klines[-1].get("day")
                            or ""))[:10]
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

    def _runtime_for(self, run: RunInstance, symbol: str, code: str,
                     strategy: Any) -> StrategyRuntime:
        key = (run.id, symbol)
        runtime = self._runtimes.get(key)
        if runtime is not None:
            if runtime.error is None:
                return runtime
            self._drop_runtime(run.id, symbol)
        cash, qty, avg_cost = self._seed_account(run, symbol)
        factory = make_strategy_factory(strategy.code)
        runtime = StrategyRuntime(
            factory, symbol=code, initial_cash=cash,
            position_qty=qty, position_price=avg_cost)
        self._runtimes[key] = runtime
        return runtime

    def _seed_account(self, run: RunInstance, symbol: str) -> tuple[float, int, float]:
        """把 run 的真实资金/持仓注入策略实例，避免策略从空仓、虚拟现金起步。"""
        if run.mode == "sim":
            pos = self.paper.positions.get(symbol)
            return (float(self.paper.cash),
                    int(pos.qty) if pos else 0,
                    float(pos.avg_cost) if pos else 0.0)
        meta = run.position_meta.get(symbol) or {}
        return (float(run.capital),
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

    def _sync_from_paper(self, run: RunInstance, symbol: str) -> None:
        """模拟盘成交后把账本状态同步回 run 的持仓/元数据。"""
        positions = dict(run.positions)
        meta = {k: dict(v) for k, v in run.position_meta.items()}
        pos = self.paper.positions.get(symbol)
        if pos is not None and pos.qty > 0:
            positions[symbol] = int(pos.qty)
            meta[symbol] = {
                "avg_cost": float(pos.avg_cost or 0),
                "high": float(pos.highest_price or 0),
                "opened_at": pos.opened_at or _now_iso(),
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

    def _run_equity(self, run: RunInstance, symbol: str,
                    price: float) -> float:
        if run.mode == "sim":
            return float(self.paper.total_asset({symbol: price}))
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

    async def _channel_readiness(self, channel: str) -> dict[str, Any]:
        """PreGate 探测通道就绪状态（fail-closed：探测失败视为未就绪）。"""
        entry = self.registry.get(channel)
        if entry is None:
            return {"ready": False, "reason": f"通道 {channel} 未注册"}
        try:
            result = await entry.probe()
        except Exception as exc:  # noqa: BLE001
            return {"ready": False, "reason": f"通道探测异常：{exc}"}
        if getattr(result, "live_allowed", False) and getattr(result, "status", "") == "ready":
            return {"ready": True, "reason": ""}
        return {"ready": False,
                "reason": getattr(result, "block_reason", "") or
                          f"status={getattr(result, 'status', 'unknown')}"}

    async def _live_funds(self, channel: str) -> tuple[float | None, str]:
        """回读实盘可用资金（券商端为准），返回 ``(金额, 数据来源)``。

        - fqgate：``/v2/trade/summary`` 的 ``availableAmount``（额度不足/未登录时为 None）
        - guling：受控端 ``balance`` 的 ``available_cash``/``cash``

        读不到时返回 ``(None, 原因)``，由调用方决定是 fail-closed 还是回退手填额度。
        """
        try:
            if channel == "fqgate":
                client = getattr(self, "fqgate_trade", None)
                if client is None:
                    return None, "fqgate 交易客户端未初始化"
                result = await client.summary()
                if not getattr(result, "ok", False):
                    return None, (getattr(result, "message", "") or "summary 调用失败")
                data = result.data if isinstance(result.data, dict) else {}
                cash = data.get("availableAmount")
                if isinstance(cash, (int, float)):
                    return float(cash), "fqgate.summary.availableAmount"
                return None, "summary 未返回 availableAmount（交易端未登录？）"
            if channel == "guling":
                result = await self.trader.balance()
                if not getattr(result, "ok", False):
                    return None, (getattr(result, "message", "") or "受控端 balance 调用失败")
                data = result.data if isinstance(result.data, dict) else {}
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
        """从策略参数/假设里取自带标的；取不到返回空列表。"""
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
