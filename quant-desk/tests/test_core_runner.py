"""运行引擎面（S3 / B4）：内核侧台账 + 客户端 I/O 的 parity。

inproc 是拆分前的形状（RunManager 直接调本进程 I/O）；http 是 kkcore 持有台账与
tick 编排、客户端执行行情/通道/模拟盘。两边的执行结果必须一致。
"""
from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest

from quant_desk import core
from quant_desk.backtest import sample_klines
from quant_desk.config import Settings
from quant_desk.kkcore.bootstrap import Kernel, default_registry
from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.runner import RunManager, RunStore
from quant_desk.strategy import StrategyCreate, StrategyService, StrategyStore

# 按 bar 序号交替：奇数 bar 空仓则买入、偶数 bar 持仓则平仓。
# 首轮 201 根 → 最后一根（201）买入，结果完全确定。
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


class FakeMarket:
    """固定返回样例日线（与 test_runner 同口径）。"""

    def __init__(self, count: int = 201) -> None:
        self.count = count

    async def klines(self, market: str, code: str, **kw) -> tuple[str, list[dict]]:
        return "test", sample_klines(market, code, self.count)

    async def catalog_cn(self, *, page_size: int = 1000,
                         max_items: int = 6000) -> list[dict]:
        return [{"symbol": "USHA600000", "market": "USHA",
                 "code": "600000", "name": "浦发银行"}]

    async def quote_snapshots(self, symbols, **kw) -> list[dict]:
        return [{"symbol": "USHA600000", "market": "USHA", "code": "600000",
                 "name": "浦发银行", "price": 10.0, "prev_close": 10.0,
                 "volume": 1_000_000.0, "amount": 9_000_000_000.0}]


class _Pregate:
    def __init__(self) -> None:
        self.status = "ready"
        self.live_allowed = True
        self.block_reason = ""


class _Entry:
    async def probe(self, *, force: bool = False) -> _Pregate:
        return _Pregate()


class FakeRegistry:
    def get(self, code: str) -> _Entry:
        return _Entry()


class _KernelThread:
    """在独立线程里跑 kkcore 的事件循环，模拟真实的独立进程边界。"""

    def __init__(self, kernel: Kernel) -> None:
        self.registry = default_registry(kernel)
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def call(self, handle: str, method: str, *args, **kwargs):
        future = asyncio.run_coroutine_threadsafe(
            self.registry.invoke(handle, method, list(args), dict(kwargs)),
            self.loop)
        return future.result(timeout=30)

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=5)


async def _make_strategy(service: StrategyService) -> str:
    strategy = await service.create(StrategyCreate(
        name="奇偶翻转", code=PARITY_CODE, explanation="测试策略"))
    await service.transition_status(strategy.id, "verified")
    return strategy.id


@pytest.fixture(autouse=True)
def _off_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    """后台循环只休眠不 tick：测试全部走手动触发，结果确定。"""
    monkeypatch.setattr("quant_desk.runner.manager.is_trading_hours",
                        lambda dt=None: False)


async def test_kernel_run_ledger(tmp_path: Path) -> None:
    kernel = Kernel(Settings(data_dir=tmp_path))
    registry = default_registry(kernel)
    assert "run" in registry.names()
    registry.open("run")

    strategy_id = await _make_strategy(kernel.strategy())
    run = await registry.invoke("run", "start_run", [], {
        "strategy_id": strategy_id, "mode": "sim",
        "symbols": ["USHA600000"], "capital": 100_000.0})
    assert run["status"] == "running"
    assert run["mode"] == "sim"

    rows = await registry.invoke("run", "list", [], {})
    assert [row["id"] for row in rows] == [run["id"]]

    stopped = await registry.invoke("run", "stop_run", [run["id"]], {})
    assert stopped["status"] == "stopped"
    assert await registry.invoke("run", "get", ["run-missing"], {}) is None


async def test_remote_run_matches_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # --- inproc：台账 + 引擎 + I/O 全在本进程 -------------------------------
    (tmp_path / "inproc").mkdir()
    (tmp_path / "http").mkdir()
    local_store = RunStore(tmp_path / "inproc" / "runs.db")
    local_strategy = StrategyService(StrategyStore(tmp_path / "inproc" / "strat.db"))
    local = RunManager(
        store=local_store, strategy_service=local_strategy,
        market=FakeMarket(), paper_account=PaperTradingAccount(),
        fqgate_trade=None, trader=None, registry=FakeRegistry())
    try:
        local_run = await local.start_run(
            strategy_id=await _make_strategy(local_strategy), mode="sim",
            symbols=["USHA600000"], capital=100_000.0)
        local_tick = await local._tick(
            local_store.get(local_run.id), manual=True)
        local_final = local_store.get(local_run.id)
    finally:
        local.shutdown()

    # --- http：台账与 tick 编排在 kkcore，I/O 在本进程 -----------------------
    kernel = Kernel(Settings(data_dir=tmp_path / "http"))
    strategy_id = await _make_strategy(kernel.strategy())
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)
    remote, remote_store = core.make_run_service(
        tmp_path / "http" / "unused.db",
        market=FakeMarket(), paper_account=PaperTradingAccount(),
        paper_book=None, fqgate_trade=None, trader=None,
        registry=FakeRegistry(), trading_rules=None, risk_control=None,
        accounts=None)
    try:
        remote_run = await remote.start_run(
            strategy_id=strategy_id, mode="sim",
            symbols=["USHA600000"], capital=100_000.0)
        remote_tick = await remote.manual_tick(remote_run.id)
        remote_final = await remote._call("get", remote_run.id)
        events = remote_store.list_events(remote_run.id)
    finally:
        remote.shutdown()
        kernel_thread.close()

    # 执行结果一致：同样的信号、同样的成交、同样的持仓
    assert [row["side"] for row in remote_tick["executed"]] == \
        [row["side"] for row in local_tick["executed"]]
    assert [row["qty"] for row in remote_tick["executed"]] == \
        [row["qty"] for row in local_tick["executed"]]
    assert remote_tick["skipped"] == local_tick["skipped"]
    assert remote_final["positions"] == local_final.positions
    assert remote_final["status"] == local_final.status
    # 模拟盘成交由客户端记账，事件与 heartbeat 落在内核台账
    assert any(row["side"] == "buy" for row in events if row.get("side"))
    assert remote_final["last_tick_at"]


async def test_remote_run_keeps_client_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """行情/模拟盘账本留在客户端：内核不反连 api，只回传判定结果。"""
    kernel = Kernel(Settings(data_dir=tmp_path))
    strategy_id = await _make_strategy(kernel.strategy())
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)

    market = FakeMarket()
    paper = PaperTradingAccount()
    remote, _ = core.make_run_service(
        tmp_path / "unused.db", market=market, paper_account=paper,
        paper_book=None, fqgate_trade=None, trader=None,
        registry=FakeRegistry(), trading_rules=None, risk_control=None,
        accounts=None)
    try:
        run = await remote.start_run(
            strategy_id=strategy_id, mode="sim",
            symbols=["USHA600000"], capital=100_000.0)
        await remote.manual_tick(run.id)
        # 成交记在客户端的模拟盘账本上
        assert paper.positions["USHA600000"].qty == 100
        readiness = await remote.channel_readiness("kktrade")
        assert readiness["ready"] is True
    finally:
        remote.shutdown()
        kernel_thread.close()
