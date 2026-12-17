"""Phase2-B：agent 工具扩容 + 调用审计。

四个断言：新工具在白名单、能分派、evidence 被记录、游客态调不到（幻觉工具同样被拒）。
全部用 ScriptedLlm / Fake 桩，不碰真实网络与模型。
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from quant_desk.agent.chat import AgentService
from quant_desk.agent.llm_client import (
    AGENT_TOOL_NAMES,
    AGENT_TOOL_SCHEMAS,
    LlmCompletion,
    ToolCallRequest,
)
from quant_desk.contracts.advice import AdviceOutcome
from quant_desk.contracts.agent import ToolCall

NEW_TOOLS = {"draft_strategy", "explain_backtest_diff", "ledger_summary"}


class FakeMarket:
    async def quote(self, securities):
        return "test", {sec: {"price": 10.0} for sec in securities}

    async def klines(self, market, code, count=250):
        return "test", [
            {"date": f"2025-01-{i + 1:02d}", "close": 100.0 + i}
            for i in range(count)
        ]


class FakeTrader:
    """与真实 RpcResult 同形：技能只读 ok / envelope。"""

    def __init__(self, offline: bool = False) -> None:
        self.offline = offline

    async def orders_filled(self):
        if self.offline:
            return SimpleNamespace(ok=False, envelope={})
        return SimpleNamespace(ok=True, envelope={"items": [
            {"code": "600000", "side": "buy", "qty": 100, "price": 10.0},
            {"code": "600001", "side": "sell", "qty": 100, "price": 11.0},
        ]})

    async def position(self):
        if self.offline:
            return SimpleNamespace(ok=False, envelope={})
        return SimpleNamespace(ok=True, envelope={
            "positions": [{"code": "600000", "qty": 100}]})

    async def balance(self):
        return SimpleNamespace(ok=True, envelope={"available_cash": 100000.0})

    async def watchlist(self):
        return SimpleNamespace(ok=True, envelope={"items": []})

    async def orders_active(self):
        return SimpleNamespace(ok=True, envelope={"items": []})


class FakeAdvice:
    def __init__(self, *, outcomes=None, executed=None, unavailable=False) -> None:
        self._outcomes = list(outcomes or [])
        self._executed = list(executed or [])
        self.unavailable = unavailable

    async def create(self, req):
        return SimpleNamespace(id="adv-audit-1")

    async def list_outcomes(self, **kwargs):
        if self.unavailable:
            raise RuntimeError("结算台账不可用")
        return list(self._outcomes)

    async def list(self, *, status=None, **kwargs):
        if self.unavailable:
            raise RuntimeError("建议台账不可用")
        return list(self._executed) if status == "executed" else []


class FakeRiskCfg:
    dry_run = True
    daily_cap = 500000.0
    max_order_value = 100000.0


class FakeRisk:
    cfg = FakeRiskCfg()

    def check(self, **kwargs):
        return SimpleNamespace(ok=True, reason="通过（测试桩）")


class ScriptedLlm:
    def __init__(self, rounds: list[LlmCompletion], ready: bool = True) -> None:
        self.rounds = list(rounds)
        self.ready = ready
        self.seen: list[list[dict[str, Any]]] = []

    def is_ready(self) -> bool:
        return self.ready

    async def chat(self, messages, tools=None):
        self.seen.append(messages)
        return (self.rounds.pop(0) if self.rounds
                else LlmCompletion(content="done"))


def make_agent(llm=None, *, trader=None, advice=None) -> AgentService:
    return AgentService(market=FakeMarket(), trader=trader or FakeTrader(),
                        advice=advice, backtest=None, risk=FakeRisk(),
                        strategy=None, llm=llm)


def _tool_text(llm: ScriptedLlm, index: int = -1) -> str:
    """取最后一轮回填给模型的 tool 消息正文。"""
    for item in reversed(llm.seen[index]):
        if item.get("role") == "tool":
            return str(item.get("content") or "")
    raise AssertionError("没有找到 tool 消息")


def test_new_tools_in_whitelist_with_schemas():
    assert NEW_TOOLS <= set(AGENT_TOOL_NAMES)
    names = [item["function"]["name"] for item in AGENT_TOOL_SCHEMAS]
    assert len(names) == len(set(names)) == 14
    # 高风险工具依旧不暴露
    assert "place_order" not in AGENT_TOOL_NAMES
    assert "cancel_order" not in AGENT_TOOL_NAMES
    params = {item["function"]["name"]: item["function"]["parameters"]
              for item in AGENT_TOOL_SCHEMAS}
    assert params["draft_strategy"]["required"] == ["intent"]
    assert "intent" in params["draft_strategy"]["properties"]
    assert "strategy_type" in params["draft_strategy"]["properties"]
    assert params["explain_backtest_diff"]["required"] == ["code"]
    for key in ("strategy_a", "strategy_b", "count"):
        assert key in params["explain_backtest_diff"]["properties"]
    assert "days" in params["ledger_summary"]["properties"]


def test_toolcall_evidence_default_keeps_positional_compat():
    old = ToolCall("market_quote", {}, "摘要", True, 5)
    assert old.evidence == {}
    audit = ToolCall("ledger_summary", {}, "摘要", True, 5,
                     {"source": "advice:outcomes"})
    assert audit.evidence == {"source": "advice:outcomes"}


async def test_draft_strategy_dispatch_records_evidence():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "d1", "draft_strategy",
            {"intent": "写一个均线趋势策略", "strategy_type": "sma_cross"})]),
        LlmCompletion(content="草稿已生成，请人工审阅。"),
    ])
    resp = await make_agent(llm).chat("帮我起草一个均线策略")

    call = resp.tool_calls[0]
    assert call.name == "draft_strategy" and call.ok
    assert call.evidence["source"] == "local:strategy_template"
    assert call.evidence["executed"] is False
    assert call.evidence["persisted"] is False
    text = _tool_text(llm)
    assert "需人工审阅，不构成投资建议" in text
    assert "class DraftStrategy(bt.Strategy)" in text
    assert "TODO" in text  # 只有草稿骨架，不是可执行策略
    assert resp.advice_card is None


async def test_explain_backtest_diff_dispatch_records_evidence(monkeypatch):
    async def fake_run(bars, strategy, cash):
        data = {
            "sma_cross": {"return_pct": 10.0, "max_drawdown_pct": 5.0,
                          "trades": {"win_rate": 60.0}},
            "rsi_reversal": {"return_pct": 20.0, "max_drawdown_pct": 8.0,
                             "trades": {"win_rate": 55.0}},
        }
        return data[strategy]

    monkeypatch.setattr("quant_desk.agent.ports._run_backtest", fake_run)
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "d2", "explain_backtest_diff",
            {"code": "600519", "strategy_a": "sma_cross",
             "strategy_b": "rsi_reversal", "count": 120})]),
        LlmCompletion(content="两份回测已对比。"),
    ])
    resp = await make_agent(llm).chat("对比两次回测")

    call = resp.tool_calls[0]
    assert call.name == "explain_backtest_diff" and call.ok
    assert call.evidence["source"] == "fqgate:klines+kernel:backtest"
    assert call.evidence["count"] == 120
    text = _tool_text(llm)
    assert "收益率" in text and "最大回撤" in text and "胜率" in text
    assert "B 更优" in text and "A 回撤更小" in text


async def test_diff_without_result_says_unknown(monkeypatch):
    async def fake_run(bars, strategy, cash):
        if strategy == "rsi_reversal":
            raise RuntimeError("回测内核不可用")
        return {"return_pct": 10.0}

    monkeypatch.setattr("quant_desk.agent.ports._run_backtest", fake_run)
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "d3", "explain_backtest_diff", {"code": "600519"})]),
        LlmCompletion(content="数据不足，判不了。"),
    ])
    resp = await make_agent(llm).chat("对比回测")

    assert resp.tool_calls[0].ok is True
    assert resp.tool_calls[0].evidence["source"].endswith("backtest")
    assert "判不了" in _tool_text(llm)


async def test_ledger_summary_dispatch_records_evidence():
    today = date.today().isoformat()
    advice = FakeAdvice(
        outcomes=[
            AdviceOutcome(advice_id="a1", settle_date=today, horizon_days=5,
                          price_at_settle=11.0, pnl_pct=10.0, outcome="win"),
            AdviceOutcome(advice_id="a2", settle_date=today, horizon_days=5,
                          price_at_settle=9.0, pnl_pct=-5.0, outcome="loss"),
        ],
        executed=[SimpleNamespace(id="a1"), SimpleNamespace(id="a2"),
                  SimpleNamespace(id="a3")],
    )
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "d4", "ledger_summary", {"days": 30})]),
        LlmCompletion(content="台账已汇总。"),
    ])
    resp = await make_agent(llm, advice=advice).chat("看看台账")

    call = resp.tool_calls[0]
    assert call.name == "ledger_summary" and call.ok
    assert call.evidence == {
        "source": "trader:orders_filled+position/advice:outcomes", "days": 30}
    text = _tool_text(llm)
    assert '"filled_count": 2' in text
    assert '"win": 1' in text and '"loss": 1' in text
    assert '"pending_settlement": 1' in text


async def test_ledger_missing_data_says_unknown_not_zero():
    advice = FakeAdvice(unavailable=True)
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "d5", "ledger_summary", {"days": 7})]),
        LlmCompletion(content="数据不足。"),
    ])
    agent = make_agent(llm, trader=FakeTrader(offline=True), advice=advice)
    resp = await agent.chat("看台账")

    assert resp.tool_calls[0].ok is True
    text = _tool_text(llm)
    assert '"filled_count": "判不了"' in text
    assert '"pending_settlement": "判不了"' in text
    assert '"win": "判不了"' in text


async def test_guest_cannot_reach_new_tools():
    agent = make_agent(ScriptedLlm([], ready=False))
    assert not (NEW_TOOLS & set(agent.GUEST_SKILLS))
    assert not (NEW_TOOLS & set(agent.GUEST_LOCKED_NAMES))
    for message in ("帮我起草策略", "解释回测差异", "台账摘要"):
        resp = await agent.chat_guest(message)
        assert resp.tool_calls == [], f"游客不该调到工具：{message}"
        assert resp.advice_card is None


async def test_hallucinated_order_tool_is_refused():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "x1", "place_order", {"code": "600519", "qty": 1000})]),
        LlmCompletion(content="下单需要你确认。"),
    ])
    resp = await make_agent(llm).chat("买入 600519")

    call = resp.tool_calls[0]
    assert call.ok is False
    assert "白名单" in call.result
    assert call.evidence == {}
    assert resp.advice_card is None
