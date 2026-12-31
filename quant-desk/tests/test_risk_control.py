"""本机风控：解锁门禁、止损/最大亏损触发、T+1 跳过与手动强平。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from quant_desk.clients.risk_control import RiskControlService
from quant_desk.core import make_risk_service
from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.rewards import RewardStore


class PriceMarket:
    """固定最新价；symbol 与价格一一对应。"""

    def __init__(self, prices: dict[str, float]) -> None:
        self.prices = prices
        self.calls: list[tuple[str, str]] = []

    async def klines(self, market: str, code: str, **kw) -> tuple[str, list[dict]]:
        self.calls.append((market, code))
        return "test", [{"close": self.prices.get(code, 0.0)}]


def make_service(tmp_path: Path, prices: dict[str, float]) -> tuple[
        RiskControlService, PaperTradingAccount, RewardStore]:
    paper = PaperTradingAccount()
    rewards = RewardStore(tmp_path / "reward.db")
    service = RiskControlService(
        tmp_path / "risk.db", paper, PriceMarket(prices), rewards,
        risk=make_risk_service())
    return service, paper, rewards


@pytest.mark.asyncio
async def test_service_allows_changes_without_reward(tmp_path: Path) -> None:
    """兑换码已取消：风控强平直接可用，不再有 PermissionError 门槛。"""
    service, _paper, _rewards = make_service(tmp_path, {"600000": 10.0})
    await service.update(enabled=True, live_enabled=True)
    st = await service.status()
    assert st.get("enabled") is True
    assert st.get("unlocked") is True
    # 没有持仓时强平是空操作，不应抛 PermissionError
    result = await service.force_close_all()
    assert result.get("closed") == []


@pytest.mark.asyncio
async def test_stop_loss_triggers_and_sells(tmp_path: Path) -> None:
    service, paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)

    paper.buy("600000", 1000, 10.0)
    # T+1：跨交易日才有可用持仓（可用量现已按日期自动滚动，不能再手改）
    paper.settle_day()

    events = await service.scan()

    assert len(events) == 1
    assert events[0]["rule"] == "STOP_LOSS"
    assert events[0]["ok"] is True
    assert "600000" not in paper.positions
    assert paper.trades[-1].side == "sell"


@pytest.mark.asyncio
async def test_t_plus_one_skips_and_records_once(tmp_path: Path) -> None:
    service, paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)

    paper.buy("600000", 1000, 10.0)  # available_qty 默认 0：当日买入不可卖

    first = await service.scan()
    second = await service.scan()

    assert first and first[0]["ok"] is False
    assert "T+1" in first[0]["reason"]
    assert second == []  # 同一原因不重复刷事件
    assert "600000" in paper.positions


@pytest.mark.asyncio
async def test_max_loss_amount_triggers_even_without_pct(tmp_path: Path) -> None:
    service, paper, rewards = make_service(tmp_path, {"600000": 8.0})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, rules=[
        {"type": "STOP_LOSS", "enabled": False, "params": {}},
        {"type": "MAX_LOSS_AMOUNT", "enabled": True,
         "params": {"max_loss_amount": 5000}},
    ])

    paper.buy("600000", 3000, 10.0)
    paper.settle_day()

    events = await service.scan()

    assert events[0]["rule"] == "MAX_LOSS_AMOUNT"
    assert events[0]["ok"] is True


@pytest.mark.asyncio
async def test_price_unavailable_is_visible_and_deduped(tmp_path: Path) -> None:
    """行情取不到价时不再静默跳过：留一条事件，同因只记一次。"""
    service, paper, rewards = make_service(tmp_path, {"600000": 0.0})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, rules=[
        {"type": "STOP_LOSS", "enabled": True, "params": {}},
    ])

    paper.buy("600000", 1000, 10.0)
    paper.positions["600000"].available_qty = 1000

    first = await service.scan()
    assert len(first) == 1
    assert first[0]["rule"] == "price_unavailable"
    assert first[0]["ok"] is False
    assert "行情不可用" in first[0]["reason"]
    # 持仓没被乱卖
    assert "600000" in paper.positions

    second = await service.scan()
    assert second == []  # 同一原因不重复刷事件


@pytest.mark.asyncio
async def test_manual_force_close_all(tmp_path: Path) -> None:
    service, paper, rewards = make_service(
        tmp_path, {"600000": 10.0, "000001": 12.0})
    rewards.redeem("KK-RISK-2026")

    paper.buy("600000", 1000, 9.0)
    paper.buy("000001", 500, 11.0)
    paper.settle_day()

    result = await service.force_close_all()

    assert len(result["closed"]) == 2
    assert not paper.positions


# --- 实盘兜底强平 ------------------------------------------------------------

class StubBroker:
    """券商持仓快照替身：返回固定行。"""

    def __init__(self, rows=None, ok: bool = True) -> None:
        self.rows = rows or []
        self.ok = ok

    async def position(self, **kw):
        return SimpleNamespace(ok=self.ok, data={"positions": self.rows})


class StubStore:
    def __init__(self, runs: list) -> None:
        self._runs = runs

    def list(self, **kw):
        return list(self._runs)

    def list_open_orders(self, run_id: str):
        return []


class StubRunner:
    """RunManager 替身：只记录 live_force_exit 调用。"""

    def __init__(self, runs: list, rows=None, ok: bool = True) -> None:
        self.store = StubStore(runs)
        self.kktrade_trade = StubBroker(rows, ok)
        self.trader = StubBroker(rows, ok)
        self.calls: list[dict] = []
        self.result: dict = {"ok": True, "pending": True}

    async def live_force_exit(self, run_id, symbol, qty, price, *, reason):
        self.calls.append({"runId": run_id, "symbol": symbol, "qty": qty,
                           "price": price, "reason": reason})
        return self.result


def live_run(run_id: str = "r1", qty: int = 500, avg_cost: float = 10.0,
             high: float = 10.5):
    return SimpleNamespace(
        id=run_id, mode="live", channel="kktrade",
        positions={"USHA600000": qty},
        position_meta={"USHA600000": {"avg_cost": avg_cost, "high": high,
                                      "opened_at": ""}},
    )


@pytest.mark.asyncio
async def test_live_stop_loss_uses_run_cost_and_broker_available(
        tmp_path: Path) -> None:
    """实盘兜底：成本价取 run 回写、可卖量取券商快照，下单走 live_force_exit。"""
    service, _paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)
    runner = StubRunner(
        [live_run()], rows=[{"stock_no": "600000", "current_amount": 500,
                             "available": 500}])
    service.attach_runs(runner)

    events = await service.scan()

    assert len(events) == 1
    assert events[0]["rule"] == "STOP_LOSS"
    assert events[0]["ok"] is True
    assert runner.calls == [{"runId": "r1", "symbol": "USHA600000",
                             "qty": 500, "price": 8.5,
                             "reason": "[系统风控] " + events[0]["reason"]}]


@pytest.mark.asyncio
async def test_live_missing_cost_only_warns(tmp_path: Path) -> None:
    """成本价缺失时只告警不强平：不能拿错成本价平真实仓位。"""
    service, _paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)
    runner = StubRunner(
        [live_run(avg_cost=0.0)],
        rows=[{"stock_no": "600000", "current_amount": 500, "available": 500}])
    service.attach_runs(runner)

    first = await service.scan()
    second = await service.scan()

    assert first and first[0]["rule"] == "live_cost_missing"
    assert first[0]["ok"] is False
    assert second == []  # 同因去重
    assert runner.calls == []


@pytest.mark.asyncio
async def test_live_broker_snapshot_unavailable_fails_closed(
        tmp_path: Path) -> None:
    """读不到券商持仓快照时不发单，只落一条可见事件。"""
    service, _paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)
    runner = StubRunner([live_run()], ok=False)
    service.attach_runs(runner)

    events = await service.scan()

    assert len(events) == 1
    assert events[0]["rule"] == "live_position_unavailable"
    assert events[0]["ok"] is False
    assert runner.calls == []


@pytest.mark.asyncio
async def test_live_available_zero_skips_and_dedupes(tmp_path: Path) -> None:
    """T+1 当日买入：券商可用量为 0 时跳过，且同一原因只记一次。"""
    service, _paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)
    runner = StubRunner(
        [live_run()], rows=[{"stock_no": "600000", "current_amount": 500,
                             "available": 0}])
    service.attach_runs(runner)

    first = await service.scan()
    second = await service.scan()

    assert first and first[0]["rule"] == "live_no_available"
    assert second == []
    assert runner.calls == []


@pytest.mark.asyncio
async def test_live_multi_instance_cannot_oversell_same_code(tmp_path: Path) -> None:
    """同一账户两个实例持有同一标的时，本轮可卖量要累计占用，不能各按全量下单。"""
    service, _paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)
    runner = StubRunner(
        [live_run("r1", qty=300), live_run("r2", qty=300)],
        rows=[{"stock_no": "600000", "current_amount": 600, "available": 400}])
    service.attach_runs(runner)

    events = await service.scan()

    assert [c["qty"] for c in runner.calls] == [300, 100]
    assert len(events) == 2


@pytest.mark.asyncio
async def test_no_runner_keeps_paper_only(tmp_path: Path) -> None:
    """未注入 RunManager（旧调用/单测）时行为不变：只扫模拟盘。"""
    service, paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True, live_enabled=True)
    paper.buy("600000", 1000, 10.0)
    paper.settle_day()

    events = await service.scan()

    assert events and events[0]["rule"] == "STOP_LOSS"


@pytest.mark.asyncio
async def test_live_fallback_requires_explicit_opt_in(tmp_path: Path) -> None:
    """只打开模拟盘风控不能自动卖真实持仓：实盘兜底必须单独开启。"""
    service, _paper, rewards = make_service(tmp_path, {"600000": 8.5})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True)  # 只开总开关（模拟盘自动风控）
    runner = StubRunner(
        [live_run()], rows=[{"stock_no": "600000", "current_amount": 500,
                             "available": 500}])
    service.attach_runs(runner)

    assert await service.scan() == []
    assert runner.calls == []

    await service.update(live_enabled=True)
    events = await service.scan()

    assert events and events[0]["rule"] == "STOP_LOSS"
    assert len(runner.calls) == 1


@pytest.mark.asyncio
async def test_live_fallback_switch_persists(tmp_path: Path) -> None:
    """实盘兜底开关要落盘：重启后不能自己变回开启（也不能丢用户的选择）。"""
    service, _paper, rewards = make_service(tmp_path, {})
    rewards.redeem("KK-RISK-2026")
    await service.update(enabled=True)

    reloaded, _paper2, _rewards2 = make_service(tmp_path, {})
    assert reloaded.enabled is True
    assert reloaded.live_enabled is False

    await service.update(live_enabled=True)
    reloaded2, _paper3, _rewards3 = make_service(tmp_path, {})
    assert reloaded2.live_enabled is True


def test_api_accepts_camel_case_live_switch(tmp_path: Path) -> None:
    """接口契约回归：前端提交 liveEnabled（camelCase）必须真正生效。

    此前后端字段写成 live_enabled，Pydantic 直接忽略未知键，界面开关点了没反应
    却回了 200——典型的"看着有、实际不发生"。
    """
    from fastapi.testclient import TestClient

    from quant_desk.api.app import create_app

    service, _paper, _rewards = make_service(tmp_path, {})
    app = create_app()
    app.state.risk_control = service
    client = TestClient(app)

    resp = client.put("/api/risk/control", json={"liveEnabled": True})
    assert resp.status_code == 200
    assert resp.json()["liveEnabled"] is True
    assert service.live_enabled is True

    status = client.get("/api/risk/control").json()
    assert status["liveEnabled"] is True

    off = client.put("/api/risk/control", json={"liveEnabled": False}).json()
    assert off["liveEnabled"] is False and service.live_enabled is False


@pytest.mark.asyncio
async def test_status_lists_live_positions_separately(tmp_path: Path) -> None:
    """状态接口把「兜底守护的实盘持仓」单列，成本缺失要显式标出。"""
    service, _paper, rewards = make_service(tmp_path, {"600000": 9.2})
    rewards.redeem("KK-RISK-2026")
    missing = SimpleNamespace(
        id="r2", mode="live", channel="guling",
        positions={"USHA000001": 200},
        position_meta={"USHA000001": {"avg_cost": 0.0}},
    )
    runner = StubRunner([live_run(), missing])
    service.attach_runs(runner)

    status = await service.status()
    live = {row["symbol"]: row for row in status["livePositions"]}

    assert set(live) == {"USHA600000", "USHA000001"}
    assert live["USHA600000"]["pnl"] == -400.0  # (9.2 - 10) * 500
    assert live["USHA600000"]["channel"] == "kktrade"
    assert live["USHA000001"]["costMissing"] is True
    assert live["USHA000001"]["lastPrice"] == 0.0
    # 模拟盘持仓与实盘持仓不混在一起
    assert status["positions"] == []
