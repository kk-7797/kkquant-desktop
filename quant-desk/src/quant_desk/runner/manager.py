"""策略运行管理器：单机模式「运行策略」的引擎侧核心。

一个 Run = 一个 asyncio 任务，交易时段内按固定间隔：
拉 K 线 → 窗口重放策略（probe 最新 bar 信号）→ 同日去重 → 执行
（sim=模拟盘账本 / live= fqgate·guling 通道，fail-closed）。

实盘通道白名单：仅 fqgate 与 guling（用户口径：FQGate 与 guling-trader-main）。
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime
from typing import Any

from ..backtest.engine import BacktestUnavailable
from ..clients.market import MarketService, MarketUnavailable
from ..monitor.engine import is_trading_hours
from ..paper_trading import PaperTradingAccount
from ..strategy.loader import make_strategy_factory
from ..strategy.service import StrategyService, StrategyStateError
from ..trading.channel_registry import ChannelRegistry
from .probe import SignalProbeError, probe_last_bar_signals
from .store import RunInstance, RunStore

__all__ = ["RunManager", "LIVE_CHANNELS"]

logger = logging.getLogger(__name__)

# 实盘通道白名单（用户口径：FQGate + guling-trader-main）
LIVE_CHANNELS = frozenset({"fqgate", "guling"})

# 非交易时段的休眠间隔（秒）——到点后只做轻量判断，不拉行情
_OFFLINE_SLEEP_SECS = 120
# 信号窗口 K 线根数：覆盖常见指标最长周期（60/120），留足预热
_WINDOW_BARS = 200
# 窗口重放给策略的现金，避免窗口内买入耗尽现金导致最新 bar 信号被拒
_PROBE_CASH = 10_000_000.0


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


class RunManager:
    """策略运行实例的启停与 tick 执行。"""

    def __init__(self, store: RunStore, strategy_service: StrategyService,
                 market: MarketService, paper_account: PaperTradingAccount,
                 fqgate_trade: Any, trader: Any,
                 registry: ChannelRegistry,
                 rewards: Any = None) -> None:
        self.store = store
        self.strategy_service = strategy_service
        self.market = market
        self.paper = paper_account
        self.fqgate_trade = fqgate_trade
        self.trader = trader
        self.registry = registry
        self.rewards = rewards
        self._tasks: dict[str, asyncio.Task] = {}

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
                factory = make_strategy_factory(strategy.code)
                signals = await asyncio.to_thread(
                    probe_last_bar_signals, factory, klines,
                    cash=_PROBE_CASH)
            except (SignalProbeError, BacktestUnavailable) as exc:
                skipped.append({"symbol": symbol, "reason": str(exc)})
                continue
            except Exception as exc:  # noqa: BLE001
                skipped.append({"symbol": symbol, "reason": f"信号探测失败：{exc}"})
                continue

            if not signals:
                continue

            last_date = (klines[-1].get("date") or klines[-1].get("day")
                         or klines[-1].get("time") or "")
            last_date = str(last_date)[:10]
            seen_date = self.store.latest_signal_date(run.id, symbol)
            if seen_date == last_date and not manual:
                continue  # 同一根 K 线的信号已执行过，幂等去重

            price = self._last_price(klines)
            for sig in signals:
                outcome = await self._execute(run, symbol, code, sig, price)
                if outcome["ok"]:
                    executed.append({**outcome, "side": sig["side"],
                                     "symbol": symbol,
                                     "signalDate": last_date})
                    self.store.add_event(
                        run.id, "signal", symbol=symbol, side=sig["side"],
                        qty=outcome.get("qty", 0), price=price,
                        detail={"signalDate": last_date,
                                "marketSource": source,
                                "mode": run.mode, "channel": run.channel,
                                "detail": outcome.get("detail", "")})
                else:
                    skipped.append({"symbol": symbol,
                                    "reason": outcome.get("reason", "")})
                    self.store.add_event(
                        run.id, "error", symbol=symbol, side=sig["side"],
                        qty=sig.get("qty", 0), price=price,
                        detail={"reason": outcome.get("reason", ""),
                                "signalDate": last_date})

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
                       sig: dict[str, Any], price: float) -> dict[str, Any]:
        """把一个信号落到 sim 账本或 live 通道。返回 {ok, qty, detail/reason}。"""
        side = sig.get("side")
        if price <= 0:
            return {"ok": False, "reason": f"最新价异常（{price}），跳过执行"}
        if side == "buy":
            return await self._exec_buy(run, symbol, code, price)
        if side == "sell":
            return await self._exec_sell(run, symbol, code, price)
        return {"ok": False, "reason": f"未知信号方向 {side}"}

    async def _exec_buy(self, run: RunInstance, symbol: str, code: str,
                        price: float) -> dict[str, Any]:
        if run.mode == "sim":
            qty = _lot_size(self.paper.cash, price)
            if qty <= 0:
                return {"ok": False, "reason": f"模拟盘资金不足（现金 {self.paper.cash:.0f}）"}
            result = self.paper.buy(symbol, qty, price)
            if not result.get("ok"):
                return {"ok": False, "reason": f"模拟盘买入失败：{result.get('reason')}"}
            return {"ok": True, "qty": qty, "detail": f"模拟盘买入 {symbol} x{qty} @ {price:.2f}"}

        # 每个标的均分运行资金：否则 N 个标的各按 capital×95% 下单会超配 N 倍
        budget = run.capital / max(len(run.symbols), 1)
        # 窗口重放看不到本 run 的历史成交，策略可能在"本已持仓"时再次给出买入信号；
        # 已有持仓则忽略，避免逐根 K 线重复加仓。
        if int(run.positions.get(symbol, 0)) > 0:
            return {"ok": False,
                    "reason": f"本 run 已持有 {symbol}，忽略重复买入信号"}
        qty = _lot_size(budget, price)
        if qty <= 0:
            return {"ok": False, "reason": f"单标的可用资金不足（{budget:.0f}）"}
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
        positions = dict(run.positions)
        positions[symbol] = positions.get(symbol, 0) + qty
        run.positions = positions
        self.store.save_positions(run.id, positions)
        return {"ok": True, "qty": qty,
                "detail": f"{run.channel} 买入 {code} x{qty} @ {price:.2f}"}

    async def _exec_sell(self, run: RunInstance, symbol: str, code: str,
                         price: float) -> dict[str, Any]:
        if run.mode == "sim":
            pos = self.paper.positions.get(symbol)
            qty = pos.available_qty if pos else 0
            if qty <= 0:
                return {"ok": False, "reason": f"模拟盘无可用持仓（{symbol}，T+1 或未持仓）"}
            result = self.paper.sell(symbol, qty, price)
            if not result.get("ok"):
                return {"ok": False, "reason": f"模拟盘卖出失败：{result.get('reason')}"}
            return {"ok": True, "qty": qty, "detail": f"模拟盘卖出 {symbol} x{qty} @ {price:.2f}"}

        qty = int(run.positions.get(symbol, 0))
        if qty <= 0:
            return {"ok": False,
                    "reason": f"本运行实例未持有 {symbol}（卖出以本 run 成交为准），跳过"}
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
        positions = dict(run.positions)
        positions[symbol] = max(0, positions.get(symbol, 0) - qty)
        if positions[symbol] == 0:
            positions.pop(symbol, None)
        run.positions = positions
        self.store.save_positions(run.id, positions)
        return {"ok": True, "qty": qty,
                "detail": f"{run.channel} 卖出 {code} x{qty} @ {price:.2f}"}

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
