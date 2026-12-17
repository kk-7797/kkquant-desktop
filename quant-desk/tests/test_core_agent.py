"""Agent 引擎面（S3 / B4）：内核侧对话编排 + 客户端 I/O 的 parity。

inproc 是拆分前的形状（AgentService 直接调本进程行情/账户/模型）；http 是 kkcore
持有对话编排、客户端执行 I/O。两边同一句话必须给出同样的回复与工具轨迹。
"""
from __future__ import annotations

import asyncio
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from quant_desk import core
from quant_desk.agent.chat import AgentService
from quant_desk.agent.llm_client import LlmCompletion, ToolCallRequest
from quant_desk.config import Settings
from quant_desk.kkcore.bootstrap import Kernel, default_registry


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


class ScriptedLlm:
    """按轮次返回脚本化 completion，记录每次收到的 messages。"""

    def __init__(self, rounds: list[LlmCompletion], ready: bool = True) -> None:
        self.rounds = list(rounds)
        self.ready = ready
        self.seen: list[list[dict[str, Any]]] = []

    def is_ready(self) -> bool:
        return self.ready

    async def chat(self, messages, tools=None):
        self.seen.append(messages)
        if self.rounds:
            return self.rounds.pop(0)
        return LlmCompletion(content="done")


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


def _make_agent(llm: ScriptedLlm) -> AgentService:
    return AgentService(market=FakeMarket(), trader=FakeTrader(),
                        advice=None, backtest=None, risk=FakeRisk(),
                        strategy=None, llm=llm)


async def _next(registry, job: str) -> dict[str, Any]:
    """取作业下一步；busy 是内核还在算，稍等再问（与真实客户端驱动一致）。"""
    # 让出一次事件循环：resume 之后内核作业要先被唤醒，才会挂出下一个动作
    await asyncio.sleep(0.01)
    for _ in range(40):
        msg = await registry.invoke("agent", "pump", [job], {})
        if msg.get("kind") != "busy":
            return msg
        await asyncio.sleep(0.05)
    raise AssertionError("作业长时间没有进展")


async def test_kernel_agent_guest_chat_is_job_driven(tmp_path: Path) -> None:
    """游客对话不需要出网：内核发动作、客户端回填，行情离线时话术一致。"""
    registry = default_registry(Kernel(Settings(data_dir=tmp_path)))
    assert "agent" in registry.names()
    registry.open("agent")

    started = await registry.invoke("agent", "chat_guest", ["诊断 600000"], {})
    job = str(started["job"])
    assert job

    first = await _next(registry, job)
    assert first["kind"] == "op"
    assert first["op"] == "quote"
    await registry.invoke(
        "agent", "resume",
        [job, {"unavailable": True, "error": "网关离线"}], {})

    second = await _next(registry, job)
    assert second["kind"] == "op"
    assert second["op"] == "gate_health"
    await registry.invoke(
        "agent", "resume", [job, {"online": False, "error": "网关离线"}], {})

    final = await _next(registry, job)
    assert final["kind"] == "done"
    assert "无法诊断 600000" in final["result"]["reply"]
    assert final["result"]["advice_card"] is None


async def test_kernel_agent_guest_blocks_locked_skills(tmp_path: Path) -> None:
    """游客态白名单在 kkcore 侧同样生效（不依赖 api 层判断）。"""
    registry = default_registry(Kernel(Settings(data_dir=tmp_path)))
    registry.open("agent")
    started = await registry.invoke("agent", "chat_guest", ["买入 600000 100 股"], {})
    job = str(started["job"])

    msg = await _next(registry, job)
    assert msg["kind"] == "done"
    assert "登录后可用" in msg["result"]["reply"]
    assert msg["result"]["tool_calls"] == []


async def test_remote_agent_matches_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rounds = [
        LlmCompletion(tool_calls=[
            ToolCallRequest("c1", "market_quote", {"securities": ["USHA600519"]})]),
        LlmCompletion(content="茅台现价 1700，多头排列。"),
    ]
    local = await _make_agent(ScriptedLlm(rounds)).chat("看看 600519")

    kernel = Kernel(Settings(data_dir=tmp_path))
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)

    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[
            ToolCallRequest("c1", "market_quote", {"securities": ["USHA600519"]})]),
        LlmCompletion(content="茅台现价 1700，多头排列。"),
    ])
    remote = core.make_agent_service(
        market=FakeMarket(), trader=FakeTrader(), advice=None,
        backtest=None, risk=FakeRisk(), strategy=None, llm=llm)
    try:
        response = await remote.chat("看看 600519")
    finally:
        kernel_thread.close()

    assert response.reply == local.reply
    assert [(c.name, c.result, c.ok) for c in response.tool_calls] == \
        [(c.name, c.result, c.ok) for c in local.tool_calls]
    # 模型调用留在客户端：内核侧没有 LlmClient，靠 pump/resume 回填
    assert len(llm.seen) == 2
    assert llm.seen[1][-1]["role"] == "tool"


async def test_remote_agent_reports_market_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """行情异常跨界后仍按「行情不可用」落工具失败，不把对话打挂。"""
    from quant_desk.clients.market import MarketUnavailable

    class OfflineMarket(FakeMarket):
        async def quote(self, securities):
            raise MarketUnavailable("网关离线")

    kernel = Kernel(Settings(data_dir=tmp_path))
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)

    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[
            ToolCallRequest("q1", "market_quote", {"securities": ["USHA600519"]})]),
        LlmCompletion(content="行情离线，无法判断。"),
    ])
    remote = core.make_agent_service(
        market=OfflineMarket(), trader=FakeTrader(), advice=None,
        backtest=None, risk=FakeRisk(), strategy=None, llm=llm)
    try:
        response = await remote.chat("600519")
    finally:
        kernel_thread.close()

    assert response.tool_calls[0].ok is False
    assert "行情不可用" in response.tool_calls[0].result
    assert response.reply == "行情离线，无法判断。"


@pytest.mark.asyncio
async def test_http_mode_preserves_tool_evidence(tmp_path: Path, monkeypatch) -> None:
    """工具调用审计字段跨进程保真：http 模式下 evidence 不能被丢掉。

    Phase2-B 给 ToolCall 加了 evidence，客户端 _chat_result 重建时必须带上，
    否则拆分部署时「每次 AI 输出可追到数据来源」的承诺会失效。
    """
    kernel = Kernel(Settings(data_dir=tmp_path))
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)

    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[
            ToolCallRequest("l1", "ledger_summary", {"days": 7})]),
        LlmCompletion(content="台账摘要如上。"),
    ])
    remote = core.make_agent_service(
        market=FakeMarket(), trader=FakeTrader(), advice=None,
        backtest=None, risk=FakeRisk(), strategy=None, llm=llm)
    try:
        response = await remote.chat("台账")
    finally:
        kernel_thread.close()

    calls = [c for c in response.tool_calls if c.name == "ledger_summary"]
    assert calls, "应记录 ledger_summary 工具调用"
    evidence = calls[0].evidence
    assert "source" in evidence and "trader" in evidence["source"]
    assert evidence.get("days") == 7
