"""策略运行器测试：store CRUD + 信号探测 + RunManager 启停与 sim/live 执行。

关键约束（对应实现）：
1. 实盘通道白名单只有 fqgate/guling，其余直接拒绝；
2. 通道 PreGate 未就绪时 fail-closed，不允许启动实盘运行；
3. 实盘 tick 拒绝用离线样例行情生成信号（不许伪装成真实行情）；
4. 同一根 K 线的信号只执行一次（同日去重）；
5. sim 走模拟盘账本，live 走通道客户端。
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from quant_desk.backtest import sample_klines
from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.runner import RunManager, RunStore
from quant_desk.runner.probe import probe_last_bar_signals
from quant_desk.strategy import StrategyCreate, StrategyService, StrategyStore

# 在窗口重放里按 bar 序号交替开平仓：偶数 bar 买入、奇数 bar 平仓。
# 201 根 K 线时最后一根 bar（201）执行的委托来自第 200 根 bar 的买入指令
# → 探测结果恰好是最后一根 bar 上的 buy 信号，测试完全确定。
PARITY_CODE = """
import backtrader as bt

class ParityFlip(bt.Strategy):
    def next(self):
        if not self.position:
            if len(self) >= 2:
                self.buy(size=100)
        elif len(self) % 2 == 1:
            self.close()
"""


@pytest.fixture
def run_store(tmp_path: Path) -> RunStore:
    return RunStore(tmp_path / "runs.db")


@pytest.fixture
def svc(tmp_path: Path) -> StrategyService:
    return StrategyService(StrategyStore(tmp_path / "strat.db"))


@pytest.fixture
def paper() -> PaperTradingAccount:
    return PaperTradingAccount()


class FakeMarket:
    """固定返回样例日线，来源可控。"""

    def __init__(self, source: str = "test", count: int = 201) -> None:
        self.source = source
        self.count = count
        self.calls: list[tuple[str, str]] = []

    async def klines(self, market: str, code: str, **kw) -> tuple[str, list[dict]]:
        self.calls.append((market, code))
        return self.source, sample_klines(market, code, self.count)


class FakePregateResult:
    def __init__(self, ready: bool, reason: str = "") -> None:
        self.status = "ready" if ready else "blocked"
        self.live_allowed = ready
        self.block_reason = reason


class FakeEntry:
    def __init__(self, ready: bool, reason: str = "") -> None:
        self._ready = ready
        self._reason = reason

    async def probe(self, *, force: bool = False) -> FakePregateResult:
        return FakePregateResult(self._ready, self._reason)


class FakeRegistry:
    """可切换就绪状态的注册表替身（模拟运行中途通道掉线）。"""

    def __init__(self, ready: bool = True, reason: str = "") -> None:
        self.ready = ready
        self.reason = reason

    def get(self, code: str) -> FakeEntry:
        return FakeEntry(self.ready, self.reason)


class FakeOrderClient:
    """记录 buy/sell 调用的假通道客户端（fqgate_trade / trader 的同接口替身）。"""

    def __init__(self, ok: bool = True, error: str | None = None) -> None:
        self.ok = ok
        self.error = error
        self.orders: list[dict] = []

    async def buy(self, *, stock_no, amount, price, order_type,
                  client_order_id=None, device_id=None):
        self.orders.append({"side": "buy", "stock_no": stock_no,
                            "amount": amount, "price": price})
        return SimpleNamespace(ok=self.ok, error=self.error)

    async def sell(self, *, stock_no, amount, price, order_type,
                   client_order_id=None, device_id=None):
        self.orders.append({"side": "sell", "stock_no": stock_no,
                            "amount": amount, "price": price})
        return SimpleNamespace(ok=self.ok, error=self.error)

    async def summary(self):
        """实盘启动会回读券商可用资金（manager._live_funds）；假客户端固定给 10 万。"""
        return SimpleNamespace(ok=True, data={"availableAmount": 100_000.0}, error=None)

    async def balance(self):
        """guling 通道的受控端余额回读替身。"""
        return SimpleNamespace(ok=True, data={"available_cash": 100_000.0}, error=None)


class FailingFundsClient(FakeOrderClient):
    """就绪但资金读不到的通道替身：summary/balance 都返回失败。"""

    def __init__(self, message: str = "交易端未登录") -> None:
        super().__init__()
        self.message = message

    async def summary(self):
        return SimpleNamespace(ok=False, data={}, message=self.message)

    async def balance(self):
        return SimpleNamespace(ok=False, data={}, message=self.message)


@pytest.fixture
def manager(run_store: RunStore, svc: StrategyService, paper: PaperTradingAccount,
            monkeypatch):
    # 关闭交易时段判断：后台循环只休眠不 tick，测试全部走手动 tick，结果确定
    monkeypatch.setattr("quant_desk.runner.manager.is_trading_hours",
                        lambda dt=None: False)
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    yield mgr
    mgr.shutdown()


async def _create_strategy(svc: StrategyService, code: str = PARITY_CODE,
                           name: str = "奇偶翻转") -> str:
    s = await svc.create(StrategyCreate(
        name=name, code=code, explanation="测试策略"))
    return s.id


# --- 信号探测 ---------------------------------------------------------------

def test_probe_last_bar_signals_buy():
    klines = sample_klines("USHA", "600000", 201)
    from quant_desk.strategy.loader import make_strategy_factory
    factory = make_strategy_factory(PARITY_CODE)
    signals = probe_last_bar_signals(factory, klines)
    assert len(signals) == 1
    assert signals[0]["side"] == "buy"
    assert signals[0]["qty"] == 100


def test_probe_last_bar_signals_sell():
    klines = sample_klines("USHA", "600000", 202)
    from quant_desk.strategy.loader import make_strategy_factory
    factory = make_strategy_factory(PARITY_CODE)
    signals = probe_last_bar_signals(factory, klines)
    assert len(signals) == 1
    assert signals[0]["side"] == "sell"


def test_probe_rejects_empty_klines():
    from quant_desk.strategy.loader import make_strategy_factory
    with pytest.raises(Exception, match="K 线"):
        probe_last_bar_signals(make_strategy_factory(PARITY_CODE), [])


# --- Store ------------------------------------------------------------------

def test_store_crud(run_store: RunStore):
    from quant_desk.runner.store import RunInstance
    run = RunInstance(id="r1", strategy_id="s1", strategy_name="A",
                      mode="sim", channel="paper", symbols=["600000"],
                      capital=100_000.0)
    run_store.create(run)
    got = run_store.get("r1")
    assert got is not None and got.status == "running"
    assert got.symbols == ["600000"]

    run_store.update_status("r1", "stopped", "手动停止")
    got = run_store.get("r1")
    assert got.status == "stopped" and got.last_error == "手动停止"
    assert got.stopped_at

    run_store.add_event("r1", "signal", symbol="600000", side="buy",
                        qty=100, price=10.0,
                        detail={"signalDate": "2026-01-01"})
    events = run_store.list_events("r1")
    assert len(events) == 1 and events[0]["side"] == "buy"
    assert run_store.latest_signal_date("r1", "600000") == "2026-01-01"

    assert run_store.delete("r1") is True
    assert run_store.get("r1") is None
    assert run_store.list_events("r1") == []


def test_store_owner_scoped_list(run_store: RunStore):
    from quant_desk.runner.store import RunInstance
    run_store.create(RunInstance(id="p1", strategy_id="s1", strategy_name="A",
                                 mode="sim", channel="paper", symbols=[],
                                 owner_scope="PERSON", owner_id="u1"))
    run_store.create(RunInstance(id="g1", strategy_id="s2", strategy_name="B",
                                 mode="sim", channel="paper", symbols=[]))
    assert {r.id for r in run_store.list()} == {"g1", "p1"}
    assert [r.id for r in run_store.list(owner_scope="PERSON",
                                         owner_id="u1")] == ["p1"]


# --- RunManager：启动校验 -----------------------------------------------------

async def test_start_run_rejects_unknown_strategy(manager: RunManager):
    with pytest.raises(ValueError, match="不存在"):
        await manager.start_run(strategy_id="nope", mode="sim",
                                symbols=["600000"])


async def test_start_run_rejects_bad_mode(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    with pytest.raises(ValueError, match="运行模式"):
        await manager.start_run(strategy_id=sid, mode="auto", symbols=["600000"])


async def test_start_run_rejects_channel_outside_whitelist(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    with pytest.raises(ValueError, match="只支持"):
        await manager.start_run(strategy_id=sid, mode="live", channel="qmt",
                                symbols=["600000"])


async def test_start_run_live_requires_ready_channel(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    strict = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry(ready=False,
                                                        reason="FQGate 未启动"))
    with pytest.raises(ValueError, match="FQGate 未启动"):
        await strict.start_run(strategy_id=sid, mode="live", channel="fqgate",
                               symbols=["600000"])
    assert strict.store.list(status="running") == []


async def test_start_run_rejects_invalid_symbols(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    with pytest.raises(ValueError, match="标的"):
        await manager.start_run(strategy_id=sid, mode="sim", symbols=["abc"])


async def test_start_run_empty_symbols_uses_strategy_symbol(svc, run_store, paper):
    """标的留空 = 用策略自带标的（params.assumptions.symbol）。"""
    strategy = await svc.create(StrategyCreate(
        name="自带标的", code=PARITY_CODE,
        params={"assumptions": {"symbol": "600519"}}, explanation="测试"))
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        run = await mgr.start_run(strategy_id=strategy.id, mode="sim", symbols=[])
        assert run.symbols == ["600519"]
        events = run_store.list_events(run.id)
        assert "strategy" in events[0]["detail"]
    finally:
        mgr.shutdown()


async def test_start_run_empty_symbols_without_strategy_symbol_rejected(manager, svc):
    sid = await _create_strategy(svc)
    with pytest.raises(ValueError, match="未自带标的"):
        await manager.start_run(strategy_id=sid, mode="sim", symbols=[])


async def test_start_run_live_uses_channel_funds(svc, run_store, paper):
    """实盘额度以通道回读的可用资金为准，手填 capital 被覆盖（兑换门槛已取消）。

    2026-11-20：取消兑换码后，实盘不再校验 rewards，改为校验通道资金；
    手填 999999 也必须被券商可用资金（假客户端 100000）覆盖。
    """
    sid = await _create_strategy(svc)
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        run = await mgr.start_run(strategy_id=sid, mode="live", channel="fqgate",
                                  symbols=["600000"], capital=999_999)
        assert run.capital == 100_000.0
    finally:
        mgr.shutdown()


async def test_live_fqgate_unreadable_funds_fail_closed(svc, run_store, paper):
    """fqgate 就绪但 summary 读不到资金 → 拒绝启动，不许回退手填额度。"""
    sid = await _create_strategy(svc)
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FailingFundsClient(),
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    try:
        with pytest.raises(ValueError, match="读不到券商可用资金"):
            await mgr.start_run(strategy_id=sid, mode="live", channel="fqgate",
                                symbols=["600000"], capital=100_000)
        assert run_store.list(status="running") == []
    finally:
        mgr.shutdown()


async def test_live_guling_unreadable_funds_fail_closed(svc, run_store, paper):
    """guling 同样 fail-closed（2026-11-20 修：此前只有 fqgate 校验资金）。"""
    sid = await _create_strategy(svc)
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FailingFundsClient(), registry=FakeRegistry(ready=True))
    try:
        with pytest.raises(ValueError, match="读不到受控端可用资金"):
            await mgr.start_run(strategy_id=sid, mode="live", channel="guling",
                                symbols=["600000"], capital=100_000)
        assert run_store.list(status="running") == []
    finally:
        mgr.shutdown()


async def test_live_tiny_funds_kept_to_the_cent(svc, run_store, paper):
    """券商可用资金 0.01 元不能被取整抹成 0（P1 回归）。"""
    sid = await _create_strategy(svc)

    class TinyFundsClient(FakeOrderClient):
        async def summary(self):
            return SimpleNamespace(ok=True, data={"availableAmount": 0.01}, message="")

    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=TinyFundsClient(),
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    try:
        run = await mgr.start_run(strategy_id=sid, mode="live", channel="fqgate",
                                  symbols=["600000"], capital=100_000)
        assert run.capital == 0.01
    finally:
        mgr.shutdown()


async def test_live_zero_funds_rejected_with_explicit_amount(svc, run_store, paper):
    """资金为 0 时提示里要带具体金额，方便用户知道是「没入金」而不是「没读到」。"""
    sid = await _create_strategy(svc)

    class ZeroFundsClient(FakeOrderClient):
        async def summary(self):
            return SimpleNamespace(ok=True, data={"availableAmount": 0.0}, message="")

    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=ZeroFundsClient(),
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    try:
        with pytest.raises(ValueError, match="可用资金为 0.00 元"):
            await mgr.start_run(strategy_id=sid, mode="live", channel="fqgate",
                                symbols=["600000"], capital=100_000)
    finally:
        mgr.shutdown()


async def test_sim_capital_kept_as_entered(manager: RunManager, svc):
    """模拟盘本金不再被引擎静默抬到 1 万（2026-11-21 修）。"""
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"], capital=2000)
    assert run.capital == 2000.0


async def test_sim_zero_capital_rejected(manager: RunManager, svc):
    """填 0 直接拒绝并给出金额，而不是悄悄改成 1 万。"""
    sid = await _create_strategy(svc)
    with pytest.raises(ValueError, match="模拟盘本金必须大于 0"):
        await manager.start_run(strategy_id=sid, mode="sim",
                                symbols=["600000"], capital=0)


async def test_start_run_rejects_duplicate_running(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    await manager.start_run(strategy_id=sid, mode="sim", symbols=["600000"])
    with pytest.raises(ValueError, match="已在运行"):
        await manager.start_run(strategy_id=sid, mode="sim", symbols=["600000"])


# --- RunManager：sim 执行 -----------------------------------------------------

async def test_sim_tick_buys_into_paper_ledger(manager: RunManager, svc, paper):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    assert run.status == "running"
    # 状态联动：draft → verified → simulating
    s = await svc.get(sid)
    assert s.status == "simulating"

    result = await manager.manual_tick(run.id)
    assert len(result["executed"]) == 1
    assert result["executed"][0]["side"] == "buy"
    assert "600000" in paper.positions
    events = manager.store.list_events(run.id, kind="signal")
    assert len(events) == 1 and events[0]["side"] == "buy"
    got = manager.store.get(run.id)
    assert got.tick_count == 1


async def test_sim_tick_dedupes_same_bar(manager: RunManager, svc, paper):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    first = await manager._tick(run)
    assert len(first["executed"]) == 1
    second = await manager._tick(run)
    assert second["executed"] == []


async def test_sim_sell_requires_position(manager: RunManager, svc, paper):
    """奇数根 K 线探测出 buy；换 202 根探测出 sell，但账本无持仓 → 跳过并记错误。"""
    sid = await _create_strategy(svc)
    manager.market = FakeMarket(count=202)  # 最后一根 bar 是 sell 信号
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    result = await manager.manual_tick(run.id)
    assert result["executed"] == []
    assert any("持仓" in x["reason"] for x in result["skipped"])
    events = manager.store.list_events(run.id, kind="error")
    assert len(events) == 1


async def test_sim_sell_closes_paper_position(manager: RunManager, svc, paper):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    await manager.manual_tick(run.id)  # buy
    assert "600000" in paper.positions
    paper.settle_day()  # T+1：次日可用量刷新
    manager.market = FakeMarket(count=202)  # 最后一根 bar 是 sell 信号
    import sqlite3
    with sqlite3.connect(manager.store._db_path) as conn:
        conn.execute("DELETE FROM run_event WHERE kind='signal'")  # 重置同日去重
    result = await manager.manual_tick(run.id)
    assert len(result["executed"]) == 1
    assert result["executed"][0]["side"] == "sell"
    assert "600000" not in paper.positions


# --- RunManager：live 执行 ----------------------------------------------------

async def test_live_tick_places_channel_order(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    live_mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=client,
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    run = await live_mgr.start_run(strategy_id=sid, mode="live",
                                   channel="fqgate", symbols=["600000"],
                                   capital=100_000.0)
    s = await svc.get(sid)
    assert s.status == "live"

    result = await live_mgr.manual_tick(run.id)
    assert len(result["executed"]) == 1
    assert len(client.orders) == 1
    order = client.orders[0]
    assert order["side"] == "buy" and order["stock_no"] == "600000"
    assert order["amount"] > 0 and order["amount"] % 100 == 0
    got = live_mgr.store.get(run.id)
    assert got.positions.get("600000", 0) == order["amount"]
    live_mgr.shutdown()


async def test_live_tick_rejects_offline_sample(manager: RunManager, svc):
    """实盘 tick 拒绝离线样例行情（不许伪装成真实行情）。"""
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    live_mgr = RunManager(
        store=manager.store, strategy_service=svc,
        market=FakeMarket(source="offline_sample"), paper_account=PaperTradingAccount(),
        fqgate_trade=client, trader=FakeOrderClient(),
        registry=FakeRegistry(ready=True))
    run = await live_mgr.start_run(strategy_id=sid, mode="live",
                                   channel="fqgate", symbols=["600000"])
    result = await live_mgr.manual_tick(run.id)
    assert result["executed"] == []
    assert any("离线样例" in x["reason"] for x in result["skipped"])
    assert client.orders == []
    live_mgr.shutdown()


async def test_live_tick_channel_down_fails_closed(manager: RunManager, svc):
    """tick 时通道掉线：不下单、记错误事件（fail-closed）。"""
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    registry = FakeRegistry(ready=True)
    live_mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=client,
        trader=FakeOrderClient(), registry=registry)
    run = await live_mgr.start_run(strategy_id=sid, mode="live",
                                   channel="fqgate", symbols=["600000"])
    registry.ready = False  # 启动后通道掉线
    registry.reason = "FQGate 掉线"
    result = await live_mgr.manual_tick(run.id)
    assert result["executed"] == []
    assert any("掉线" in x["reason"] for x in result["skipped"])
    assert client.orders == []
    live_mgr.shutdown()


async def test_live_sell_uses_run_positions(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    live_mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=client,
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    run = await live_mgr.start_run(strategy_id=sid, mode="live",
                                   channel="fqgate", symbols=["600000"])
    await live_mgr.manual_tick(run.id)  # buy
    import sqlite3
    with sqlite3.connect(live_mgr.store._db_path) as conn:
        conn.execute("DELETE FROM run_event WHERE kind='signal'")
    run = live_mgr.store.get(run.id)
    live_mgr.market = FakeMarket(count=202)  # sell 信号
    result = await live_mgr.manual_tick(run.id)
    assert len(result["executed"]) == 1
    sell_orders = [o for o in client.orders if o["side"] == "sell"]
    assert len(sell_orders) == 1
    got = live_mgr.store.get(run.id)
    assert "600000" not in got.positions
    live_mgr.shutdown()


# --- RunManager：跳过原因可见 -------------------------------------------------

class DeadMarket:
    """行情不可用：klines 直接抛 MarketUnavailable。"""

    def __init__(self) -> None:
        self.calls = 0

    async def klines(self, market: str, code: str, **kw):
        self.calls += 1
        from quant_desk.clients.market import MarketUnavailable
        raise MarketUnavailable("FQGate 不可达")


async def test_skipped_tick_surfaces_reason_once(manager: RunManager, svc):
    """行情不可用时：lastError 带原因，且连续 tick 只落一条事件（不刷屏）。"""
    sid = await _create_strategy(svc)
    manager.market = DeadMarket()
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])

    first = await manager.manual_tick(run.id)
    assert first["executed"] == []
    got = manager.store.get(run.id)
    assert "行情不可用" in got.last_error

    second = await manager.manual_tick(run.id)
    assert second["executed"] == []
    events = manager.store.list_events(run.id, kind="info")
    # started + tick_skipped；第二次 tick 原因未变，不再重复记录
    skipped_events = [e for e in events if '"tick_skipped"' in e["detail"]]
    assert len(skipped_events) == 1


# --- RunManager：停止与恢复 ---------------------------------------------------

async def test_stop_run_transitions_strategy(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    stopped = await manager.stop_run(run.id)
    assert stopped.status == "stopped" and stopped.stopped_at
    s = await svc.get(sid)
    assert s.status == "stopped"


async def test_delete_rejects_running(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    with pytest.raises(ValueError, match="先停止"):
        await manager.delete_run(run.id)
    await manager.stop_run(run.id)
    await manager.delete_run(run.id)
    assert manager.store.get(run.id) is None


async def test_recover_restarts_running_instances(manager: RunManager, svc,
                                                  paper):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    # 模拟引擎重启：清空内存任务，重建 manager，recover 应重新拉起
    manager.shutdown()
    fresh = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    assert await fresh.recover() == 1
    assert manager.store.get(run.id).status == "running"
    fresh.shutdown()
