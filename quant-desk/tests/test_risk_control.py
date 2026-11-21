"""本机风控：解锁门禁、止损/最大亏损触发、T+1 跳过与手动强平。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.rewards import RewardStore
from quant_desk.risk.control import RiskControlService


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
        tmp_path / "risk.db", paper, PriceMarket(prices), rewards)
    return service, paper, rewards


@pytest.mark.asyncio
async def test_service_allows_changes_without_reward(tmp_path: Path) -> None:
    """兑换码已取消：风控强平直接可用，不再有 PermissionError 门槛。"""
    service, _paper, _rewards = make_service(tmp_path, {"600000": 10.0})
    service.update(enabled=True)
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
    service.update(enabled=True)

    paper.buy("600000", 1000, 10.0)
    paper.positions["600000"].available_qty = 1000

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
    service.update(enabled=True)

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
    service.update(enabled=True, rules=[
        {"type": "STOP_LOSS", "enabled": False, "params": {}},
        {"type": "MAX_LOSS_AMOUNT", "enabled": True,
         "params": {"max_loss_amount": 5000}},
    ])

    paper.buy("600000", 3000, 10.0)
    paper.positions["600000"].available_qty = 3000

    events = await service.scan()

    assert events[0]["rule"] == "MAX_LOSS_AMOUNT"
    assert events[0]["ok"] is True


@pytest.mark.asyncio
async def test_price_unavailable_is_visible_and_deduped(tmp_path: Path) -> None:
    """行情取不到价时不再静默跳过：留一条事件，同因只记一次。"""
    service, paper, rewards = make_service(tmp_path, {"600000": 0.0})
    rewards.redeem("KK-RISK-2026")
    service.update(enabled=True, rules=[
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
    paper.positions["600000"].available_qty = 1000
    paper.buy("000001", 500, 11.0)
    paper.positions["000001"].available_qty = 500

    result = await service.force_close_all()

    assert len(result["closed"]) == 2
    assert not paper.positions
