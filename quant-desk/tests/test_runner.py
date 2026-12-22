"""策略运行器测试：store CRUD + 信号探测 + RunManager 启停与 sim/live 执行。

关键约束（对应实现）：
1. 实盘通道白名单只有 fqgate/guling，其余直接拒绝；
2. 通道 PreGate 未就绪时 fail-closed，不允许启动实盘运行；
3. 实盘 tick 拒绝用离线样例行情生成信号（不许伪装成真实行情）；
4. 同一根 K 线的信号只执行一次（同日去重）；
5. sim 走模拟盘账本，live 走通道客户端。
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace

import pytest

from quant_desk.backtest import sample_klines
from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.runner import RunManager, RunStore
from quant_desk.runner.probe import SignalProbeError, StrategyRuntime
from quant_desk.strategy import StrategyCreate, StrategyService, StrategyStore
from quant_desk.trading_rules import TradingRules

# 按 bar 序号交替：奇数 bar 空仓则买入、偶数 bar 持仓则平仓。
# 首轮 201 根 → 最后一根（201）买入；下一个新 bar（202）平仓，测试完全确定。
PARITY_CODE = """
import backtrader as bt

class ParityFlip(bt.Strategy):
    def next(self):
        if len(self) % 2 == 1:
            if not self.position:
                self.buy(size=100)
        elif self.position:
            self.close()
"""

# 无论有没有仓位都发出卖出：验证「无持仓卖出」被跳过。
SELL_ONLY_CODE = """
import backtrader as bt

class SellOnly(bt.Strategy):
    def next(self):
        if len(self) >= 2:
            self.sell(size=100)
"""


def _shift_dates(rows: list[dict], days: int) -> list[dict]:
    """把样例 K 线整体平移，用来模拟「出现了新交易日」。"""
    out = []
    for row in rows:
        day = dt.date.fromisoformat(str(row["date"])) + dt.timedelta(days=days)
        out.append({**row, "date": day.isoformat()})
    return out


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
    """固定返回样例日线；advance() 模拟进入下一个交易日。"""

    def __init__(self, source: str = "test", count: int = 201) -> None:
        self.source = source
        self.count = count
        self.offset = 0
        self.override = None
        self.calls: list[tuple[str, str]] = []

    def advance(self, days: int = 1) -> FakeMarket:
        self.count += days
        self.offset += days
        return self

    async def klines(self, market: str, code: str, **kw) -> tuple[str, list[dict]]:
        self.calls.append((market, code))
        rows = sample_klines(market, code, self.count)
        if self.offset:
            rows = _shift_dates(rows, self.offset)
        if self.override is not None:
            rows = self.override(rows)
        return self.source, rows

    async def catalog_cn(self, *, page_size: int = 1000,
                         max_items: int = 6000) -> list[dict[str, str]]:
        """自动选股目录替身：固定三只，成交额从高到低。"""
        return [
            {"symbol": "USHA600000", "market": "USHA", "code": "600000", "name": "浦发银行"},
            {"symbol": "USHA600036", "market": "USHA", "code": "600036", "name": "招商银行"},
            {"symbol": "USHA601318", "market": "USHA", "code": "601318", "name": "中国平安"},
        ][:max(1, max_items)]

    async def quote_snapshots(self, symbols, *, batch_size: int = 100,
                              concurrency: int = 8) -> list[dict]:
        amounts = {"USHA600000": 9_000_000_000.0,
                   "USHA600036": 6_000_000_000.0,
                   "USHA601318": 3_000_000_000.0}
        return [
            {"symbol": s, "market": s[:4], "code": s[4:],
             "name": s, "price": 10.0, "prev_close": 10.0,
             "volume": 1_000_000.0, "amount": amounts.get(s, 0.0)}
            for s in symbols if s in amounts
        ]


class LimitUpMarket(FakeMarket):
    """把 600036 的现价抬到涨停，用来验证自动选股阶段先过滤。"""

    async def quote_snapshots(self, symbols, **kw) -> list[dict]:
        rows = await super().quote_snapshots(symbols, **kw)
        for row in rows:
            if row.get("code") == "600036":
                row["price"] = 11.0
        return rows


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
    """记录 buy/sell 调用的假通道客户端（fqgate_trade / trader 的同接口替身）。

    实盘「提交 ≠ 成交」：buy/sell 只受理委托，成交由 fill_all() 模拟柜台回报，
    再由 RunManager 对账（orders_filled / orders_active）回写持仓。
    """

    def __init__(self, ok: bool = True, error: str | None = None) -> None:
        self.ok = ok
        self.error = error
        self.orders: list[dict] = []
        self.fills: list[dict] = []
        self.active: list[dict] = []
        self._seq = 0

    async def _submit(self, side: str, stock_no, amount, price,
                      client_order_id):
        self._seq += 1
        coid = client_order_id or f"fake-{self._seq}"
        self.orders.append({"side": side, "stock_no": stock_no,
                            "amount": amount, "price": price,
                            "client_order_id": coid})
        if not self.ok:
            return SimpleNamespace(ok=False, error=self.error,
                                   data={}, message=self.error or "通道拒绝")
        return SimpleNamespace(ok=True, error=None,
                               data={"entrustNo": f"E{self._seq}"})

    async def buy(self, *, stock_no, amount, price, order_type,
                  client_order_id=None, device_id=None):
        return await self._submit("buy", stock_no, amount, price,
                                  client_order_id)

    async def sell(self, *, stock_no, amount, price, order_type,
                   client_order_id=None, device_id=None):
        return await self._submit("sell", stock_no, amount, price,
                                  client_order_id)

    def fill_all(self, price: float | None = None) -> None:
        """模拟柜台把已提交的委托全部成交（成交回报按 clientOrderId 匹配）。"""
        done = {f["clientOrderId"] for f in self.fills}
        for order in self.orders:
            coid = order["client_order_id"]
            if coid in done:
                continue
            self.fills.append({
                "clientOrderId": coid,
                "status": "全部成交",
                "成交数量": order["amount"],
                "成交价格": price if price is not None else order["price"],
            })

    def reject_all(self, note: str = "废单") -> None:
        """模拟柜台把已提交的委托全部废单。"""
        for order in self.orders:
            self.fills.append({"clientOrderId": order["client_order_id"],
                               "status": note})

    async def orders_filled(self, **kw):
        return SimpleNamespace(ok=True, data=list(self.fills), error=None)

    async def orders_active(self, **kw):
        return SimpleNamespace(ok=True, data=list(self.active), error=None)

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


@pytest.fixture(autouse=True)
def _isolate_trading_hours(monkeypatch):
    """后台循环只休眠不 tick，测试全部走手动触发，结果确定（与真实交易时段解耦）。

    自构造 ``RunManager`` 的用例同样受此隔离，避免交易时段后台 loop 抢跑下单污染断言。
    """
    monkeypatch.setattr("quant_desk.runner.manager.is_trading_hours",
                        lambda dt=None: False)


@pytest.fixture
def manager(run_store: RunStore, svc: StrategyService, paper: PaperTradingAccount):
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
    # 启动闸门只放行「已发布」策略：测试策略统一先发布，再用于启动类用例。
    await svc.transition_status(s.id, "verified")
    return s.id


# --- 持久策略实例 -------------------------------------------------------------

def _runtime(code: str = PARITY_CODE) -> StrategyRuntime:
    from quant_desk.strategy.loader import make_strategy_factory
    return StrategyRuntime(make_strategy_factory(code), symbol="600000",
                           initial_cash=1_000_000.0)


def test_persistent_runtime_buys_on_first_live_bar():
    runtime = _runtime()
    try:
        intents = runtime.push(sample_klines("USHA", "600000", 201))
        assert len(intents) == 1
        assert intents[0].side == "buy"
        assert intents[0].size == 100
    finally:
        runtime.stop()


def test_persistent_runtime_keeps_state_across_new_bars():
    """同一个实例跨 bar 保留持仓：202 这根新 bar 应平仓，而不是再次买入。"""
    runtime = _runtime()
    try:
        assert [i.side for i in runtime.push(
            sample_klines("USHA", "600000", 201))] == ["buy"]
        assert [i.side for i in runtime.push(
            _shift_dates(sample_klines("USHA", "600000", 202), 1))] == ["sell"]
        # 同一根未收盘 bar 的重复推送不重复触发
        assert runtime.push(
            _shift_dates(sample_klines("USHA", "600000", 202), 1)) == []
    finally:
        runtime.stop()


def test_persistent_runtime_rejects_empty_klines():
    runtime = _runtime()
    try:
        with pytest.raises(SignalProbeError, match="K 线"):
            runtime.push([])
    finally:
        runtime.stop()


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

    # 持仓元数据/策略风控状态随 run 持久化（止损止盈与重启恢复依赖）
    run_store.save_positions("r1", {"600000": 100})
    run_store.save_position_meta(
        "r1", {"600000": {"avg_cost": 10.5, "high": 11.0}})
    run_store.save_risk_state(
        "r1", {"config": {}, "state": {"daily_signals": 1}})
    run_store.update_phase("r1", "waiting_open", "2026-01-05T09:30")
    got = run_store.get("r1")
    assert got.positions["600000"] == 100
    assert got.position_meta["600000"]["avg_cost"] == 10.5
    assert got.risk_state["state"]["daily_signals"] == 1
    assert got.phase == "waiting_open"
    assert got.next_open_at == "2026-01-05T09:30"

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


async def test_start_run_rejects_unpublished_draft(manager: RunManager, svc):
    """草稿（未发布）不能启动：否则会绕过发布闸门被悄悄抬成 simulating。"""
    s = await svc.create(StrategyCreate(
        name="草稿策略", code=PARITY_CODE, explanation="测试"))
    with pytest.raises(ValueError, match="草稿（未发布）"):
        await manager.start_run(strategy_id=s.id, mode="sim", symbols=["600000"])


async def test_start_run_rejects_stopped_strategy(manager: RunManager, svc):
    """已停止的策略要先重新发布：不能靠启动动作自动补状态。"""
    sid = await _create_strategy(svc)
    await svc.transition_status(sid, "stopped")
    with pytest.raises(ValueError, match="已停止"):
        await manager.start_run(strategy_id=sid, mode="sim", symbols=["600000"])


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
        await strict.start_run(strategy_id=sid, mode="live", channel="kktrade",
                               symbols=["600000"])
    assert strict.store.list(status="running") == []


async def test_start_run_rejects_invalid_symbols(manager: RunManager, svc):
    sid = await _create_strategy(svc)
    with pytest.raises(ValueError, match="标的"):
        await manager.start_run(strategy_id=sid, mode="sim", symbols=["abc"])


async def test_start_run_empty_symbols_goes_auto_even_with_strategy_symbol(svc, run_store, paper):
    """标的留空 = 自动选股：即使策略自带 600519，也不能被引擎悄悄回退。"""
    strategy = await svc.create(StrategyCreate(
        name="自带标的", code=PARITY_CODE,
        params={"assumptions": {"symbol": "600519"}}, explanation="测试"))
    await svc.transition_status(strategy.id, "verified")
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        run = await mgr.start_run(strategy_id=strategy.id, mode="sim", symbols=[])
        assert run.symbols == []
        assert run.symbols_source == "auto"
        events = run_store.list_events(run.id)
        assert any('"symbolsSource": "auto"' in str(e["detail"])
                   for e in events)
    finally:
        mgr.shutdown()


async def test_start_run_empty_symbols_without_strategy_symbol_goes_auto(manager, svc):
    """标的留空：无论策略有没有自带标的，都进入自动选股，不再拒绝启动。"""
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim", symbols=[])
    assert run.status == "running"
    assert run.symbols == []
    assert run.symbols_source == "auto"


async def test_auto_universe_scans_and_trades(manager, svc, paper):
    """自动选股：开盘扫成交额榜 → 策略买入信号命中 → 改标的列表并成交。"""
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim", symbols=[],
                                  capital=300_000)
    assert run.symbols_source == "auto"

    result = await manager.manual_tick(run.id)
    assert len(result["executed"]) == 3, result
    assert len(paper.positions) == 3
    refreshed = manager.store.get(run.id)
    assert refreshed is not None
    assert set(refreshed.symbols) == {"USHA600000", "USHA600036", "USHA601318"}
    assert any('"event": "auto_universe"' in str(e["detail"])
               for e in manager.store.list_events(run.id))

    # 同日不重复扫，也不重复成交（同一根 bar 去重）
    second = await manager.manual_tick(run.id)
    assert second["executed"] == []


async def test_auto_universe_filters_limit_up_candidates(manager, svc, paper):
    """涨停票在自动选股阶段就过滤，不占名额、不生成注定被拒的买单。"""
    manager.market = LimitUpMarket()
    manager.trading_rules = TradingRules()
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim", symbols=[],
                                  capital=300_000)

    result = await manager.manual_tick(run.id)
    assert len(result["executed"]) == 2, result
    refreshed = manager.store.get(run.id)
    assert refreshed is not None
    assert set(refreshed.symbols) == {"USHA600000", "USHA601318"}
    assert any('"filtered": 1' in str(e["detail"])
               for e in manager.store.list_events(run.id))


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
        run = await mgr.start_run(strategy_id=sid, mode="live", channel="kktrade",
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
            await mgr.start_run(strategy_id=sid, mode="live", channel="kktrade",
                                symbols=["600000"], capital=100_000)
        assert run_store.list(status="running") == []
    finally:
        mgr.shutdown()


async def test_live_guling_rejected_after_channel_split(svc, run_store, paper):
    """2.0.1 起 guling 不再允许实盘：启动前就按白名单拒绝。"""
    sid = await _create_strategy(svc)
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FailingFundsClient(), registry=FakeRegistry(ready=True))
    try:
        with pytest.raises(ValueError, match="实盘通道只支持 KKTrade"):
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
        run = await mgr.start_run(strategy_id=sid, mode="live", channel="kktrade",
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
            await mgr.start_run(strategy_id=sid, mode="live", channel="kktrade",
                                symbols=["600000"], capital=100_000)
    finally:
        mgr.shutdown()


async def test_live_start_reserves_capital_of_other_running_instances(
        svc, run_store, paper):
    """同一券商账户只回读一份可用资金：第二个实盘实例拿不到已被预留的额度。"""
    sid_a = await _create_strategy(svc, name="实例A")
    sid_b = await _create_strategy(svc, name="实例B")
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        first = await mgr.start_run(strategy_id=sid_a, mode="live",
                                    channel="kktrade", symbols=["600000"])
        assert first.capital == 100_000.0

        with pytest.raises(ValueError, match="其他运行中的实盘实例预留"):
            await mgr.start_run(strategy_id=sid_b, mode="live",
                                channel="kktrade", symbols=["600000"])
        assert [r.id for r in run_store.list(status="running")] == [first.id]
    finally:
        mgr.shutdown()


async def test_live_start_uses_capital_left_after_other_invested(
        svc, run_store, paper):
    """已投入成本不重复扣：预留额 = 实例本金 − 已投入成本。"""
    sid_a = await _create_strategy(svc, name="实例A")
    sid_b = await _create_strategy(svc, name="实例B")
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        first = await mgr.start_run(strategy_id=sid_a, mode="live",
                                    channel="kktrade", symbols=["600000"])
        # 实例 A 已投入 2 万（1000 股 × 20 元），券商可用资金里已扣掉这 2 万
        run_store.save_positions(first.id, {"USHA600000": 1000})
        run_store.save_position_meta(
            first.id, {"USHA600000": {"avg_cost": 20.0, "high": 21.0}})

        second = await mgr.start_run(strategy_id=sid_b, mode="live",
                                     channel="kktrade", symbols=["600000"])
        assert second.capital == 20_000.0
    finally:
        mgr.shutdown()


async def test_sim_run_does_not_reserve_live_capital(svc, run_store, paper):
    """模拟盘实例与券商资金无关，不能挤占实盘额度。"""
    sid_sim = await _create_strategy(svc, name="模拟")
    sid_live = await _create_strategy(svc, name="实盘")
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        await mgr.start_run(strategy_id=sid_sim, mode="sim", symbols=["600000"])
        live = await mgr.start_run(strategy_id=sid_live, mode="live",
                                   channel="kktrade", symbols=["600000"])
        assert live.capital == 100_000.0
    finally:
        mgr.shutdown()


async def test_live_force_exit_submits_once_and_respects_open_order(
        svc, run_store, paper):
    """风控兜底平仓走实盘卖出，同一标的有未成交委托时不再重复发单。"""
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=client,
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        run = await mgr.start_run(strategy_id=sid, mode="live",
                                  channel="kktrade", symbols=["600000"])
        run_store.save_positions(run.id, {"USHA600000": 1000})
        run_store.save_position_meta(
            run.id, {"USHA600000": {"avg_cost": 10.0, "high": 11.0}})

        first = await mgr.live_force_exit(
            run.id, "USHA600000", 1000, 8.5, reason="[系统风控] 止损")
        assert first["ok"] is True and first.get("pending") is True
        assert [(o["side"], o["amount"]) for o in client.orders] == [("sell", 1000)]

        second = await mgr.live_force_exit(
            run.id, "USHA600000", 1000, 8.5, reason="[系统风控] 止损")
        assert second["ok"] is False and "未成交的卖出委托" in second["reason"]
        assert len(client.orders) == 1
    finally:
        mgr.shutdown()


async def test_reconcile_live_applies_fallback_fill(svc, run_store, paper):
    """兜底平仓后即使 tick 停摆，也要能通过外部对账回写持仓与委托状态。"""
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    mgr = RunManager(
        store=run_store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=client,
        trader=FakeOrderClient(), registry=FakeRegistry())
    try:
        run = await mgr.start_run(strategy_id=sid, mode="live",
                                  channel="kktrade", symbols=["600000"])
        run_store.save_positions(run.id, {"USHA600000": 1000})
        run_store.save_position_meta(
            run.id, {"USHA600000": {"avg_cost": 10.0, "high": 11.0}})

        await mgr.live_force_exit(
            run.id, "USHA600000", 1000, 8.5, reason="[系统风控] 止损")
        assert run_store.list_open_orders(run.id)  # 提交后待成交

        client.fill_all()
        refreshed = await mgr.reconcile_live(run.id)

        assert refreshed is not None
        assert refreshed.positions == {}
        assert run_store.list_open_orders(run.id) == []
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
    """策略发出卖出但账本无持仓 → 跳过并记错误。"""
    sid = await _create_strategy(svc, code=SELL_ONLY_CODE, name="无脑卖出")
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    result = await manager.manual_tick(run.id)
    assert result["executed"] == []
    assert any("未持有" in x["reason"] for x in result["skipped"])
    events = manager.store.list_events(run.id, kind="error")
    assert len(events) == 1


async def test_sim_sell_closes_paper_position(manager: RunManager, svc, paper):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    await manager.manual_tick(run.id)  # buy
    assert "600000" in paper.positions
    paper.settle_day()  # T+1：次日可用量刷新
    manager.market.advance()  # 进入下一个交易日 → 策略平仓
    result = await manager.manual_tick(run.id)
    assert len(result["executed"]) == 1
    assert result["executed"][0]["side"] == "sell"
    assert "600000" not in paper.positions


async def test_sim_sell_t_plus_1_blocks_then_retries(manager: RunManager, svc, paper):
    """T+1 拦截卖出后丢实例；结算后再 tick，应基于真实持仓重放并重试卖出。"""
    sid = await _create_strategy(svc)
    manager.trading_rules = TradingRules()
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                 symbols=["600000"])
    await manager.manual_tick(run.id)  # buy
    manager.market.advance()  # 次日：策略想卖，但 paper 可用量仍是 0
    blocked = await manager.manual_tick(run.id)
    assert blocked["executed"] == []
    assert any("T+1" in x["reason"] for x in blocked["skipped"])
    paper.settle_day()
    retried = await manager.manual_tick(run.id)
    assert len(retried["executed"]) == 1
    assert retried["executed"][0]["side"] == "sell"
    assert "600000" not in paper.positions


async def test_sim_multi_symbol_splits_budget(manager: RunManager, svc, paper):
    """两个标的按 capital/2 分配预算，避免先 tick 的标的吃光全部本金。"""
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                  symbols=["600000", "600519"],
                                  capital=100_000)
    result = await manager.manual_tick(run.id)
    assert len(result["executed"]) == 2
    for symbol in ("600000", "600519"):
        pos = paper.positions[symbol]
        assert pos.qty * pos.avg_cost <= 50_000 + 1e-6


# --- RunManager：live 执行 ----------------------------------------------------

async def test_live_tick_places_channel_order(manager: RunManager, svc):
    """提交 ≠ 成交：先落委托，柜台回报成交后才更新持仓。"""
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    live_mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=client,
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    run = await live_mgr.start_run(strategy_id=sid, mode="live",
                                   channel="kktrade", symbols=["600000"],
                                   capital=100_000.0)
    s = await svc.get(sid)
    assert s.status == "live"

    result = await live_mgr.manual_tick(run.id)
    assert len(result["executed"]) == 1
    assert result["executed"][0]["pending"] is True
    assert len(client.orders) == 1
    order = client.orders[0]
    assert order["side"] == "buy" and order["stock_no"] == "600000"
    assert order["amount"] > 0 and order["amount"] % 100 == 0
    # 委托已落库，但持仓不动（避免把已提交当已成交）
    got = live_mgr.store.get(run.id)
    assert got.positions == {}
    assert live_mgr.store.list_open_orders(run.id)[0]["qty"] == order["amount"]

    # 柜台回报全部成交 → 对账后持仓才更新
    client.fill_all()
    await live_mgr._reconcile_orders(live_mgr.store.get(run.id))
    got = live_mgr.store.get(run.id)
    assert got.positions.get("600000", 0) == order["amount"]
    assert live_mgr.store.list_open_orders(run.id) == []
    live_mgr.shutdown()


async def test_live_rejected_order_keeps_position_unchanged(manager: RunManager, svc):
    """柜台废单：持仓不变，委托标记 rejected，并落错误事件。"""
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    live_mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=client,
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    run = await live_mgr.start_run(strategy_id=sid, mode="live",
                                   channel="kktrade", symbols=["600000"])
    await live_mgr.manual_tick(run.id)
    client.reject_all()
    await live_mgr._reconcile_orders(live_mgr.store.get(run.id))
    got = live_mgr.store.get(run.id)
    assert got.positions == {}
    assert live_mgr.store.list_open_orders(run.id) == []
    events = live_mgr.store.list_events(run.id, kind="error")
    assert any("order_rejected" in str(e["detail"]) for e in events)
    live_mgr.shutdown()


async def test_live_orders_use_unique_client_order_ids(manager: RunManager, svc):
    """同一秒内两个标的下单，client_order_id 不能相撞。"""
    sid = await _create_strategy(svc)
    client = FakeOrderClient()
    live_mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=client,
        trader=FakeOrderClient(), registry=FakeRegistry(ready=True))
    run = await live_mgr.start_run(strategy_id=sid, mode="live",
                                   channel="kktrade",
                                   symbols=["600000", "600519"],
                                   capital=200_000.0)
    result = await live_mgr.manual_tick(run.id)
    assert len(result["executed"]) == 2
    ids = [o["client_order_id"] for o in client.orders]
    assert len(ids) == 2 and len(set(ids)) == 2
    assert all(i.startswith(f"qd-{run.id}-") for i in ids)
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
                                   channel="kktrade", symbols=["600000"])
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
                                   channel="kktrade", symbols=["600000"])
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
                                   channel="kktrade", symbols=["600000"])
    await live_mgr.manual_tick(run.id)  # 买入：提交委托
    client.fill_all()  # 柜台成交
    await live_mgr._reconcile_orders(live_mgr.store.get(run.id))
    held = live_mgr.store.get(run.id).positions.get("600000", 0)
    assert held > 0

    live_mgr.market.advance()  # 下一个交易日 → 策略平仓
    result = await live_mgr.manual_tick(run.id)
    assert len(result["executed"]) == 1
    assert result["executed"][0]["pending"] is True
    sell_orders = [o for o in client.orders if o["side"] == "sell"]
    assert len(sell_orders) == 1 and sell_orders[0]["amount"] == held
    # 卖出委托提交但未成交，持仓仍在
    assert live_mgr.store.get(run.id).positions.get("600000", 0) == held

    client.fill_all()
    await live_mgr._reconcile_orders(live_mgr.store.get(run.id))
    got = live_mgr.store.get(run.id)
    assert "600000" not in got.positions
    live_mgr.shutdown()


# --- RunManager：风控前置 -----------------------------------------------------

class FakeRiskControl:
    """RiskControlService 的最小替身：只提供 run 引擎用到的开关与规则。"""

    def __init__(self, enabled: bool = True,
                 rules: list[dict] | None = None) -> None:
        self.enabled = enabled
        self.rules = rules or []

    async def ensure_rules(self) -> list[dict]:
        return self.rules


async def test_trading_rules_blocks_limit_up_buy(manager: RunManager, svc, paper):
    """收盘价贴着涨停时禁止买入，避免废单。"""
    manager.trading_rules = TradingRules()

    def limit_up(rows: list[dict]) -> list[dict]:
        prev = float(rows[-2]["close"])
        px = round(prev * 1.10 + 0.01, 2)
        rows[-1] = {**rows[-1], "open": px, "high": px, "low": px, "close": px}
        return rows

    manager.market.override = limit_up
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                  symbols=["600000"])
    result = await manager.manual_tick(run.id)
    assert result["executed"] == []
    assert any("涨停" in x["reason"] for x in result["skipped"])
    assert "600000" not in paper.positions


async def test_trading_rules_blocks_suspended_buy(manager: RunManager, svc, paper):
    """停牌（成交量为 0）时禁止买入。"""
    manager.trading_rules = TradingRules()

    def suspended(rows: list[dict]) -> list[dict]:
        rows[-1] = {**rows[-1], "volume": 0}
        return rows

    manager.market.override = suspended
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                  symbols=["600000"])
    result = await manager.manual_tick(run.id)
    assert result["executed"] == []
    assert any("停牌" in x["reason"] for x in result["skipped"])


async def test_strategy_risk_blocks_second_signal_same_day(manager: RunManager,
                                                           svc, paper):
    """策略级每日信号上限：第二次买入被拦，卖出不受影响。"""
    strategy = await svc.create(StrategyCreate(
        name="限额策略", code=PARITY_CODE,
        params={"risk": {"max_signals_per_day": 1}}, explanation="测试"))
    await svc.transition_status(strategy.id, "verified")
    run = await manager.start_run(strategy_id=strategy.id, mode="sim",
                                  symbols=["600000"])
    first = await manager.manual_tick(run.id)
    assert len(first["executed"]) == 1 and first["executed"][0]["side"] == "buy"
    paper.settle_day()
    manager.market.advance()
    second = await manager.manual_tick(run.id)
    assert len(second["executed"]) == 1 and second["executed"][0]["side"] == "sell"
    manager.market.advance()
    third = await manager.manual_tick(run.id)
    assert third["executed"] == []
    assert any("每日信号上限" in x["reason"] for x in third["skipped"])


async def test_stop_loss_forces_sell_before_strategy_signal(manager, svc, paper):
    """启用退出规则后，持仓亏损触发硬止损，先于策略自己的卖出执行。"""
    risk = FakeRiskControl(rules=[{
        "type": "STOP_LOSS", "enabled": True,
        "params": {"stop_loss_pct": 0.01}, "priority": 10}])
    mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry(),
        risk_control=risk)
    try:
        sid = await _create_strategy(svc)
        run = await mgr.start_run(strategy_id=sid, mode="sim",
                                  symbols=["600000"])
        await mgr.manual_tick(run.id)  # buy
        paper.positions["600000"].avg_cost *= 1.5  # 浮亏 33%
        paper.settle_day()
        mgr.market.advance()
        result = await mgr.manual_tick(run.id)
        assert len(result["executed"]) == 1
        assert result["executed"][0]["side"] == "sell"
        assert result["executed"][0]["source"] == "risk"
        assert "600000" not in paper.positions
        events = mgr.store.list_events(run.id, kind="signal")
        assert any('"riskExit": true' in str(e["detail"]) for e in events)
    finally:
        mgr.shutdown()


async def test_live_tick_persists_running_high_for_trailing_stop(manager, svc):
    """实盘 tick 必须推进持有期最高价，否则移动止损永远停在买入价。"""
    risk = FakeRiskControl(rules=[{
        "type": "TRAILING_STOP", "enabled": True,
        "params": {"trailing_pct": 0.05}, "priority": 10}])
    mgr = RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=PaperTradingAccount(), fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry(),
        risk_control=risk)
    try:
        sid = await _create_strategy(svc)
        run = await mgr.start_run(strategy_id=sid, mode="live",
                                  channel="kktrade", symbols=["600000"])
        mgr.store.save_positions(run.id, {"USHA600000": 100})
        mgr.store.save_position_meta(run.id, {"USHA600000": {
            "avg_cost": 10.0, "high": 10.0, "opened_at": ""}})
        run = mgr.store.get(run.id)

        # 涨到 12：先刷新最高价，本身不触发回撤
        assert await mgr._risk_exits(
            run, "USHA600000", [{"date": "2026-01-05", "close": 12.0}]) == []
        assert mgr.store.get(run.id).position_meta["USHA600000"]["high"] == 12.0

        # 回撤到 11.3（-5.83% ≥ 5%）应触发移动止损
        intents = await mgr._risk_exits(
            run, "USHA600000", [{"date": "2026-01-06", "close": 11.3}])
        assert intents and intents[0].side == "sell"
        assert "移动止损" in intents[0].reason
    finally:
        mgr.shutdown()


# --- 策略信号 → 建议台账 -------------------------------------------------------

class FakeAdvice:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[object, dict]] = []

    async def create_signal(self, req, **kwargs):
        if self.fail:
            raise RuntimeError("ledger down")
        self.calls.append((req, kwargs))
        return "sig-test"


def _manager_with(manager: RunManager, svc, paper, **kwargs) -> RunManager:
    return RunManager(
        store=manager.store, strategy_service=svc, market=FakeMarket(),
        paper_account=paper, fqgate_trade=FakeOrderClient(),
        trader=FakeOrderClient(), registry=FakeRegistry(), **kwargs)


async def test_executed_signal_writes_strategy_ledger(manager, svc, paper):
    advice = FakeAdvice()
    mgr = _manager_with(manager, svc, paper, advice=advice)
    try:
        sid = await _create_strategy(svc)
        run = await mgr.start_run(strategy_id=sid, mode="sim",
                                  symbols=["600000"])
        result = await mgr.manual_tick(run.id)
        assert len(result["executed"]) == 1
        assert len(advice.calls) == 1
        req, kwargs = advice.calls[0]
        assert req.strategy_id == sid
        assert req.symbol == "600000" and req.market == "USHA"
        assert req.side == "buy" and req.is_paper is True
        assert req.qty == result["executed"][0]["qty"] > 0
        assert "自动执行" in req.reason
        assert req.fill_price == result["executed"][0]["fill_price"]
        assert req.amount == pytest.approx(req.fill_price * req.qty)
        assert req.commission > 0
        assert req.total_fee == pytest.approx(
            req.commission + req.stamp_duty + req.transfer_fee)
        assert req.fee_source == "paper"
        assert req.fee_profile is not None
        assert kwargs["owner_scope"] == "GUEST"
    finally:
        mgr.shutdown()


async def test_signal_ledger_failure_does_not_block_trade(manager, svc, paper):
    advice = FakeAdvice(fail=True)
    mgr = _manager_with(manager, svc, paper, advice=advice)
    try:
        sid = await _create_strategy(svc)
        run = await mgr.start_run(strategy_id=sid, mode="sim",
                                  symbols=["600000"])
        result = await mgr.manual_tick(run.id)
        assert len(result["executed"]) == 1
        assert "600000" in paper.positions
        events = mgr.store.list_events(run.id, kind="error")
        assert any('signal_ledger_failed' in str(e["detail"]) for e in events)
    finally:
        mgr.shutdown()


async def test_run_off_hours_reports_waiting_open(manager, svc):
    sid = await _create_strategy(svc)
    run = await manager.start_run(strategy_id=sid, mode="sim",
                                  symbols=["600000"])
    assert run.phase == "waiting_open"
    assert run.next_open_at
    stored = manager.store.get(run.id)
    assert stored is not None and stored.phase == "waiting_open"
    assert stored.next_open_at == run.next_open_at
    events = manager.store.list_events(run.id, kind="info")
    assert any('"waiting_open"' in str(e["detail"]) for e in events)


# --- RunManager：跳过原因可见 -------------------------------------------------


def test_next_session_start_skips_holidays():
    """长假期间「下一个开盘」要指到假期之后，不能落在假日的 09:30。"""
    from datetime import datetime

    from quant_desk.clients.hours import reset_holiday_source
    from quant_desk.runner.manager import _next_session_start

    reset_holiday_source()
    holidays = frozenset({"2026-10-01", "2026-10-02", "2026-10-05",
                          "2026-10-06", "2026-10-07"})
    # 节前最后一天收盘后 → 应直接跳到 10-08 09:30
    assert _next_session_start(datetime(2026, 9, 30, 15, 30), holidays) \
        == datetime(2026, 10, 8, 9, 30)
    # 假期中段（10-05 周一上午）→ 同样跳到 10-08
    assert _next_session_start(datetime(2026, 10, 5, 10, 0), holidays) \
        == datetime(2026, 10, 8, 9, 30)
    # 没有节假日的普通周五收盘后 → 下周一
    assert _next_session_start(datetime(2026, 10, 23, 15, 30)) \
        == datetime(2026, 10, 26, 9, 30)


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
