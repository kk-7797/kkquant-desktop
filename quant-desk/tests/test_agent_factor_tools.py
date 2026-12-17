"""Agent 内置因子工具：只读因子检验接进 function-calling 白名单。

覆盖：白名单/schema、单标的报告分派与 evidence 审计、长序列裁剪不丢统计量、
样本不足失败显性、横截面失败标的列入 failures 不静默、少于 5 只拦截、
全部取数失败显性、游客态不可达。全部用桩，不碰真实网关与模型。
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from quant_desk.agent.chat import AgentService
from quant_desk.agent.llm_client import (
    AGENT_TOOL_NAMES,
    AGENT_TOOL_SCHEMAS,
    LlmCompletion,
    ToolCallRequest,
)
from quant_desk.clients.market import MarketUnavailable

FACTOR_TOOLS = {"factor_report", "factor_cross_section", "factor_compare"}


def _bars(slope: float, n: int = 90) -> list[dict[str, Any]]:
    """确定性价格序列（凸项让动量对未来收益有区分度），日期可跨月且唯一。"""
    out: list[dict[str, Any]] = []
    for i in range(n):
        date = f"2025-{1 + i // 28:02d}-{i % 28 + 1:02d}"
        price = 100.0 + slope * i + 0.3 * i * i
        out.append({"date": date, "open": price, "high": price,
                    "low": price, "close": price, "volume": 1_000_000})
    return out


class FactorMarket:
    def __init__(self, *, failures: dict[str, str] | None = None,
                 slopes: dict[str, float] | None = None,
                 short: bool = False) -> None:
        self.failures = failures or {}
        self.slopes = slopes or {}
        self.short = short

    async def klines(self, market, code, count=250):
        kind = self.failures.get(code)
        if kind == "unavailable":
            raise MarketUnavailable("行情网关离线")
        if kind == "empty":
            return "test", []
        if kind == "error":
            raise RuntimeError("数据源异常")
        if self.short:
            return "test", _bars(0.5, n=8)
        return "test", _bars(self.slopes.get(code, 1.0), n=min(int(count), 90))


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


def make_agent(market: FactorMarket, llm: ScriptedLlm) -> AgentService:
    return AgentService(market=market, trader=SimpleNamespace(),
                        advice=None, backtest=None, risk=None,
                        strategy=None, llm=llm)


def _tool_text(llm: ScriptedLlm, index: int = -1) -> str:
    for item in reversed(llm.seen[index]):
        if item.get("role") == "tool":
            return str(item.get("content") or "")
    raise AssertionError("没有找到 tool 消息")


def test_factor_tools_in_whitelist_with_schemas():
    assert set(AGENT_TOOL_NAMES) >= FACTOR_TOOLS
    names = [item["function"]["name"] for item in AGENT_TOOL_SCHEMAS]
    assert len(names) == len(set(names)) == 17
    assert "place_order" not in AGENT_TOOL_NAMES

    params = {item["function"]["name"]: item["function"]["parameters"]
              for item in AGENT_TOOL_SCHEMAS}
    report = params["factor_report"]
    assert report["required"] == ["code"]
    for key in ("code", "market", "factor", "count", "horizon",
                "layers", "window"):
        assert key in report["properties"]
    assert "momentum" in report["properties"]["factor"]["description"]

    cross = params["factor_cross_section"]
    assert cross["required"] == ["codes"]
    assert cross["properties"]["codes"]["type"] == "array"
    assert cross["properties"]["codes"]["items"]["type"] == "string"
    for key in ("market", "factor", "count", "horizon", "layers", "window"):
        assert key in cross["properties"]

    compare = params["factor_compare"]
    assert compare["required"] == ["code"]
    assert compare["properties"]["factors"]["type"] == "array"
    assert compare["properties"]["factors"]["items"]["type"] == "string"
    for key in ("market", "factors", "count", "horizon", "layers", "window"):
        assert key in compare["properties"]


async def test_factor_report_dispatch_records_evidence_and_compacts_series():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "f1", "factor_report",
            {"code": "600519", "factor": "momentum", "count": 90,
             "horizon": 3, "layers": 5, "window": 20})]),
        LlmCompletion(content="因子报告已生成。"),
    ])
    resp = await make_agent(FactorMarket(), llm).chat("检验 600519 的动量因子")

    call = resp.tool_calls[0]
    assert call.name == "factor_report" and call.ok
    assert call.evidence == {
        "source": "fqgate:klines+factor:report", "code": "600519",
        "market": "USHA", "factor": "momentum", "count": 90,
        "horizon": 3, "layers": 5, "window": 20,
    }
    data = json.loads(_tool_text(llm))
    assert data["factor"] == "momentum"
    # 统计量保留、长序列裁剪成条目数（避免 4000 字符上下文截断成非法 JSON）
    assert data["ic"]["ic"] > 0
    assert "rows" in data["layered"]
    assert data["oos"]["ic_mean"] > 0
    assert "ic_series" not in data["oos"]
    assert isinstance(data["oos"]["series_count"], int)
    assert resp.advice_card is None


async def test_factor_report_short_history_is_explicit_error_not_zero():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "f2", "factor_report", {"code": "600519", "count": 8})]),
        LlmCompletion(content="样本不足，判不了。"),
    ])
    resp = await make_agent(FactorMarket(short=True), llm).chat("检验因子")

    call = resp.tool_calls[0]
    assert call.ok is True
    data = json.loads(_tool_text(llm))
    assert "样本不足" in data["ic"]["error"]
    assert "样本不足" in data["layered"]["error"]
    # 失败显性：不返回 0 冒充结论
    assert "ic_mean" not in data["ic"]


async def test_cross_section_dispatch_lists_failures_and_keeps_report():
    codes = ["600519", "600036", "601318", "600000",
             "000858", "600276", "000333", "000651"]
    slopes = {"600519": 0.4, "600036": 0.8, "601318": 1.2,
              "600000": 1.6, "000858": 2.0, "600276": 2.4}
    failures = {"000333": "unavailable", "000651": "empty"}
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "c1", "factor_cross_section",
            {"codes": codes, "factor": "momentum", "count": 90,
             "horizon": 3, "layers": 2, "window": 10})]),
        LlmCompletion(content="横截面检验完成。"),
    ])
    agent = make_agent(FactorMarket(failures=failures, slopes=slopes), llm)
    resp = await agent.chat("帮我做多标的横截面因子检验")

    call = resp.tool_calls[0]
    assert call.name == "factor_cross_section" and call.ok
    assert call.evidence == {
        "source": "fqgate:klines+factor:cross_section", "codes": 8,
        "market": "USHA", "factor": "momentum", "count": 90,
        "horizon": 3, "layers": 2, "window": 10,
    }
    data = json.loads(_tool_text(llm))
    assert data["requestedCodes"] == 8
    assert data["availableCodes"] == 6
    reasons = {f["code"]: f["reason"] for f in data["failures"]}
    assert set(reasons) == {"000333", "000651"}
    assert "行情" in reasons["000333"]
    assert "K 线" in reasons["000651"]
    # 可用标的仍出结论；长序列裁剪但保留分层/统计量
    assert "error" not in data["ic"]
    assert data["ic"]["ic_mean"] > 0
    assert "series" not in data["ic"]
    assert isinstance(data["ic"]["series_count"], int)
    assert "rows" in data["layered"]
    assert resp.advice_card is None


async def test_cross_section_rejects_fewer_than_five_codes():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "c2", "factor_cross_section",
            {"codes": ["600519", "600036", "601318"]})]),
        LlmCompletion(content="至少需要 5 只标的。"),
    ])
    resp = await make_agent(FactorMarket(), llm).chat("横截面检验")

    call = resp.tool_calls[0]
    assert call.ok is False
    assert "至少需要 5 只" in call.result
    assert "至少需要 5 只" in _tool_text(llm)


async def test_cross_section_all_unavailable_is_explicit():
    codes = ["600519", "600036", "601318", "600000", "000858", "600276"]
    failures = {c: "unavailable" for c in codes}
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "c3", "factor_cross_section", {"codes": codes})]),
        LlmCompletion(content="行情不可用，判不了。"),
    ])
    resp = await make_agent(FactorMarket(failures=failures), llm).chat("横截面检验")

    call = resp.tool_calls[0]
    assert call.ok is False
    assert "行情不可用" in call.result
    assert resp.advice_card is None


async def test_factor_compare_dispatch_all_builtin_records_evidence():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "fc1", "factor_compare",
            {"code": "600519", "count": 90, "horizon": 3,
             "layers": 2, "window": 10})]),
        LlmCompletion(content="多因子横评已生成。"),
    ])
    resp = await make_agent(FactorMarket(), llm).chat("横评 600519 的内置因子")

    call = resp.tool_calls[0]
    assert call.name == "factor_compare" and call.ok
    assert call.evidence == {
        "source": "fqgate:klines+factor:compare", "code": "600519",
        "market": "USHA", "factors": "all", "count": 90,
        "horizon": 3, "layers": 2, "window": 10,
    }
    data = json.loads(_tool_text(llm))
    names = [row["factor"] for row in data["factors"]]
    assert names == ["momentum", "reversal", "volatility", "volume_ratio"]
    by_name = {row["factor"]: row for row in data["factors"]}
    assert by_name["momentum"]["ic"] > 0
    assert "不排序" in data["note"]
    assert resp.advice_card is None


async def test_factor_compare_unknown_factor_row_error_is_visible():
    llm = ScriptedLlm([
        LlmCompletion(tool_calls=[ToolCallRequest(
            "fc2", "factor_compare",
            {"code": "600519", "factors": ["momentum", "no_such"],
             "count": 90, "horizon": 3, "layers": 2, "window": 10})]),
        LlmCompletion(content="其中一个因子判不了。"),
    ])
    resp = await make_agent(FactorMarket(), llm).chat("横评两个因子")

    call = resp.tool_calls[0]
    assert call.ok is True
    assert call.evidence["factors"] == ["momentum", "no_such"]
    data = json.loads(_tool_text(llm))
    assert data["factors"][0]["factor"] == "momentum"
    assert data["factors"][0]["ic"] > 0
    bad = data["factors"][1]
    assert bad["factor"] == "no_such" and bad["status"] == "error"
    assert bad["ic"] is None
    assert "未知因子" in bad["errors"]["factor"]


async def test_guest_cannot_reach_factor_tools():
    agent = make_agent(FactorMarket(), ScriptedLlm([], ready=False))
    assert not (FACTOR_TOOLS & set(agent.GUEST_SKILLS))
    assert not (FACTOR_TOOLS & set(agent.GUEST_LOCKED_NAMES))
    for message in ("帮我检验 600519 的动量因子", "横截面因子检验", "因子研报",
                    "多因子横评"):
        resp = await agent.chat_guest(message)
        assert resp.tool_calls == [], f"游客不该调到工具：{message}"
        assert resp.advice_card is None
