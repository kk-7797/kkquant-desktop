"""P0：LLM function-calling 闭环。

守四件事：
1. 配了 LLM 时走 ReAct：模型请求工具 → 真实执行 → 结果回填 → 模型汇总。
2. 模型幻觉出 place_order 等白名单外工具时，拒绝执行、不下单。
3. LLM 抛错/不可用时降级回关键词技能路由，对话不挂。
4. 游客态永不触达 LLM（零出网纪律，历史测试 test_agent_guest_chat 已覆盖，这里再加固）。
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from quant_desk.agent.chat import AgentService
from quant_desk.agent.llm_client import (
    LlmCompletion,
    LlmError,
    ToolCallRequest,
)
from quant_desk.clients.market import MarketUnavailable


class FakeMarket:
    async def quote(self, securities):
        return "test", {"USHA600519": {"price": 1700.0}}

    async def klines(self, market, code, count=250):
        start = date(2025, 1, 1)
        return "test", [
            {"date": (start + timedelta(days=i)).isoformat(),
             "open": 1000.0 + i, "high": 1010.0 + i, "low": 990.0 + i,
             "close": 1000.0 + i, "volume": 1000}
            for i in range(count)
        ]


class FakeTrader:
    async def balance(self):
        return {"ok": True, "envelope": {"available_cash": 200000.0}}

    async def position(self):
        return {"ok": True, "envelope": {"positions": []}}

    async def watchlist(self):
        return {"ok": True, "envelope": {"items": []}}

    async def orders_active(self):
        return {"ok": True, "envelope": {"items": []}}

    async def orders_filled(self):
        return {"ok": True, "envelope": {"items": []}}


class FakeRiskCfg:
    dry_run = True
    daily_cap = 500000.0
    max_order_value = 100000.0


class FakeRisk:
    cfg = FakeRiskCfg()

    def check(self, **kwargs):
        class Verdict:
            ok = True
            reason = "通过（测试桩）"
        return Verdict()


class FakeAdvice:
    async def create(self, req):
        class A:
            id = "adv-test-1"
        return A()


class ScriptedLlm:
    """按轮次返回脚本化 completion，记录每次收到的 messages。"""
    def __init__(self, rounds: list[LlmCompletion], ready: bool = True) -> None:
        self.rounds = list(rounds)
        self.ready = ready
        self.seen: list[list[dict]] = []

    def is_ready(self) -> bool:
        return self.ready

    async def chat(self, messages, tools=None):
        self.seen.append(messages)
        if self.rounds:
            return self.rounds.pop(0)
        return LlmCompletion(content="done")


def make_agent(llm=None, market=None) -> AgentService:
    return AgentService(market=market or FakeMarket(), trader=FakeTrader(),
                        advice=FakeAdvice(), backtest=None, risk=FakeRisk(),
                        strategy=None, llm=llm)


@pytest.mark.asyncio
async def test_react_executes_tools_then_aggregates(monkeypatch):
    async def fake_backtest(*args, **kwargs):
        return {"return_pct": 0.1, "max_drawdown_pct": 0.05}

    monkeypatch.setattr("quant_desk.agent.ports._run_backtest", fake_backtest)
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[
            ToolCallRequest("c1", "market_quote", {"securities": ["USHA600519"]})]),
        LlmCompletion(content="茅台现价 1700，多头排列。"),
    ])
    resp = await make_agent(llm).chat("看看 600519")

    assert resp.reply == "茅台现价 1700，多头排列。"
    assert [c.name for c in resp.tool_calls] == ["market_quote"]
    assert resp.tool_calls[0].ok is True
    # 第一轮带 system+user，第二轮应回填 assistant(tool_calls)+tool 结果
    assert len(llm.seen) == 2
    assert llm.seen[0][0]["role"] == "system"
    assert llm.seen[1][-1]["role"] == "tool"
    assert llm.seen[1][-1]["tool_call_id"] == "c1"


@pytest.mark.asyncio
async def test_hallucinated_order_tool_is_refused():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[
            ToolCallRequest("x1", "place_order", {"code": "600519", "qty": 1000})]),
        LlmCompletion(content="抱歉，下单需要你确认。"),
    ])
    resp = await make_agent(llm).chat("买入 600519")

    assert resp.tool_calls[0].ok is False
    assert "白名单" in resp.tool_calls[0].result
    assert "权限" in resp.tool_calls[0].result or "确认" in resp.reply
    assert resp.advice_card is None, "拒绝的工具绝不能产生建议卡片"


@pytest.mark.asyncio
async def test_trade_advice_produces_card_without_placing_order():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[
            ToolCallRequest("t1", "trade_advice", {"message": "买入 600519 100 股"})]),
        LlmCompletion(content="已生成建议，请确认。"),
    ])
    resp = await make_agent(llm).chat("买入 600519 100 股")
    assert resp.advice_card is not None
    assert resp.advice_card["advice_id"] == "adv-test-1"
    assert resp.advice_card["symbol"] == "600519"


@pytest.mark.asyncio
async def test_llm_error_falls_back_to_keyword_route():
    class BrokenLlm:
        def is_ready(self): return True
        async def chat(self, messages, tools=None):
            raise LlmError("模型超时")

    resp = await make_agent(BrokenLlm()).chat("帮助")
    assert "Octop" in resp.reply  # 关键词路由的 _skill_help
    assert "我能做这些事" in resp.reply


@pytest.mark.asyncio
async def test_not_ready_llm_falls_back():
    llm = ScriptedLlm([], ready=False)
    resp = await make_agent(llm).chat("盘前简报")
    assert "盘前简报" in resp.reply
    assert llm.seen == [], "未就绪的 LLM 不应被调用"


@pytest.mark.asyncio
async def test_iteration_cap_yields_honest_fallback():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(f"c{i}", "market_quote",
                                                  {"securities": ["USHA600519"]})])
        for i in range(10)
    ])
    agent = make_agent(llm)
    agent.max_llm_iterations = 2
    resp = await agent.chat("看看行情")
    assert "查到了这些信息" in resp.reply
    assert len(resp.tool_calls) == 2


@pytest.mark.asyncio
async def test_tool_failure_is_reported_not_crashed():
    class OfflineMarket(FakeMarket):
        async def quote(self, securities):
            raise MarketUnavailable("网关离线")

    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[
            ToolCallRequest("q1", "market_quote", {"securities": ["USHA600519"]})]),
        LlmCompletion(content="行情离线，无法判断。"),
    ])
    resp = await make_agent(llm, market=OfflineMarket()).chat("600519")
    assert resp.tool_calls[0].ok is False
    assert "离线" in resp.reply
