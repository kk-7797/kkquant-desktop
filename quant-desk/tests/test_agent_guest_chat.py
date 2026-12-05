"""T39 / PA-02：游客本地 AI 的白名单与"不返回建议卡片"。

守四件事（验收矩阵 T39 原文）：
1. 只开 ``help`` / ``diagnose``；
2. ``trade`` / ``review`` / ``briefing`` / ``risk_check`` / ``scan`` 必须回"登录后可用"，
   且一条工具都不调（不能"先查行情再说不行"）；
3. ``advice_card`` 恒为 None；
4. 游客帮助不能把登录态能力写成"现在能做"（那会让游客以为入口没找到）。
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from quant_desk.agent.chat import AgentService
from quant_desk.clients.fqgate import FQGateUnavailable
from quant_desk.clients.market import MarketUnavailable


class FakeMarket:
    def __init__(self, offline: bool = False) -> None:
        self.offline = offline

    async def quote(self, securities):
        if self.offline:
            raise MarketUnavailable("行情网关不可达（测试桩）")
        return "test", {"USHA600519": {"price": 1700.0}}

    async def klines(self, market, code, count=250):
        if self.offline:
            raise MarketUnavailable("行情网关不可达（测试桩）")
        start = date(2025, 1, 1)
        bars = []
        for i in range(count):
            d = start + timedelta(days=i)
            bars.append({
                "date": d.isoformat(),
                "open": 1000.0 + i,
                "high": 1010.0 + i,
                "low": 990.0 + i,
                "close": 1000.0 + i,
                "volume": 1000,
            })
        return "test", bars


class FakeTrader:
    async def balance(self):
        return {"cash": 100000.0}


def make_agent(market=None) -> AgentService:
    return AgentService(market=market or FakeMarket(), trader=FakeTrader(),
                        advice=None, backtest=None, risk=None, strategy=None)


@pytest.mark.asyncio
@pytest.mark.parametrize("message,label", [
    ("买入 600519 100 股", "下单建议"),
    ("盘前简报", "盘前简报"),
    ("盘后复盘", "持仓复盘"),
    ("扫描信号", "信号扫描"),
    ("风险体检", "风险体检"),
])
async def test_locked_skills_say_login_required_and_call_no_tools(message, label):
    resp = await make_agent().chat_guest(message)
    assert "登录后可用" in resp.reply
    assert label in resp.reply
    assert resp.tool_calls == [], "被锁的技能不能先调工具再拒绝"
    assert resp.advice_card is None


async def test_guest_help_does_not_advertise_locked_capabilities():
    resp = await make_agent().chat_guest("帮助")
    assert "诊断" in resp.reply
    assert "登录后可用" in resp.reply
    # 旧文案里的"买入 600000 1000 股"示例会让游客以为能下单
    assert "买入 600000" not in resp.reply
    assert resp.advice_card is None


async def test_empty_message_prompts_without_calling_tools():
    resp = await make_agent().chat_guest("   ")
    assert "诊断" in resp.reply
    assert resp.tool_calls == []
    assert resp.advice_card is None


async def test_diagnose_runs_local_tools_and_never_returns_card(monkeypatch):
    captured = {}

    async def fake_backtest(*args, **kwargs):
        captured["called"] = True
        return {"return_pct": 0.12, "max_drawdown_pct": 0.08}

    monkeypatch.setattr("quant_desk.agent.ports._run_backtest", fake_backtest)
    resp = await make_agent().chat_guest("诊断 600519")
    assert "诊断 600519" in resp.reply
    names = [c.name for c in resp.tool_calls]
    assert names == ["market_quote", "market_klines", "backtest"]
    assert all(c.ok for c in resp.tool_calls)
    assert captured.get("called") is True
    assert resp.advice_card is None


async def test_offline_market_refuses_to_guess(monkeypatch):
    async def _boom(*args, **kwargs):
        pytest.fail("行情离线时不该跑回测")

    monkeypatch.setattr("quant_desk.agent.ports._run_backtest", _boom)
    resp = await make_agent(FakeMarket(offline=True)).chat_guest("诊断 600519")
    assert "行情网关离线" in resp.reply
    assert "1700" not in resp.reply, "不能凭记忆编现价"
    assert resp.advice_card is None


class FakeGate:
    """FQGate 健康桩：ok=True 表示网关在线（与 /api/health 的 market.online 同判据）。"""

    def __init__(self, ok: bool = True) -> None:
        self.ok = ok

    async def health(self):
        if not self.ok:
            raise FQGateUnavailable("FQGate 不可达（测试桩）")
        return {"status": "ok"}


async def test_gateway_online_but_quote_missing_is_not_reported_as_offline():
    """网关健康、只是这次取不到报价时，不能笼统说"行情网关离线"。

    客户端状态条读 ``/api/health`` 的 ``market.online``（只看网关健康探测），
    而智能体原先用 ``market.quote`` 当判据——两者不一致时用户会看到
    "行情在线"却被告知"行情网关离线"，所以这里把两种归因分开。
    """
    market = FakeMarket(offline=True)
    market.fqgate = FakeGate(ok=True)          # 网关本身是通的
    resp = await make_agent(market).chat_guest("诊断 600519")
    assert "行情网关在线" in resp.reply
    assert "行情网关离线" not in resp.reply
    assert "无法诊断 600519" in resp.reply
    assert "1700" not in resp.reply, "不能凭记忆编现价"
