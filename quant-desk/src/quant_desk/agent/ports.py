"""Agent 的引擎面 I/O（S3 / B4）：取数、查账、风控核对、回测、模型调用。

``AgentService`` 保留对话编排（技能路由 / ReAct 循环 / 建议卡片组装），本模块只提供
它需要的「入参 → 数据」动作：

- inproc：``LocalAgentPorts`` 直接调用本进程对象，行为与拆分前完全一致；
- http：kkcore 侧的 ``RemoteAgentPorts`` 把动作挂到作业上，客户端 ``pump`` 取走、
  执行完 ``resume`` 回填（见 ``agent/service.py``）。

异常语义：本进程抛什么异常，跨界后按数据回传再抛同样的异常类型（``MarketUnavailable``
/ ``LlmError``），这样 ``AgentService`` 的降级与文案不需要分叉。
"""
from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from ..clients.kkdate import KKDateUnavailable
from ..clients.market import MarketUnavailable
from .llm_client import LlmCompletion, LlmError, ToolCallRequest

__all__ = ["LocalAgentPorts", "RemoteAgentPorts", "TraderReply"]


async def _run_backtest(bars: list[dict[str, Any]], strategy: str,
                        cash: float) -> dict[str, Any]:
    """回测走内核句柄：延迟导入避免 ``core`` ↔ ``agent`` 的循环依赖。"""
    from ..core import make_backtest_service

    return await make_backtest_service().run(bars, strategy=strategy, cash=cash)


@dataclass
class TraderReply:
    """受控端查询结果的跨界形态：技能只读 ``ok`` / ``envelope``。"""

    ok: bool
    envelope: dict[str, Any]


class LocalAgentPorts:
    """本进程 I/O：把动作转给 ``AgentService`` 持有的对象。"""

    def __init__(self, agent: Any) -> None:
        self._agent = agent

    async def call(self, op: str, payload: dict[str, Any] | None = None) -> Any:
        handler = getattr(self, f"_op_{op}", None)
        if handler is None:
            raise ValueError(f"未知的 Agent I/O 动作：{op}")
        return await handler(dict(payload or {}))

    async def _op_quote(self, payload: dict[str, Any]) -> tuple[str, Any]:
        return await self._agent.market.quote(list(payload.get("securities") or []))

    async def _op_klines(self, payload: dict[str, Any]) -> tuple[str, Any]:
        return await self._agent.market.klines(
            str(payload["market"]), str(payload["code"]),
            count=int(payload.get("count") or 0))

    async def _op_gate_health(self, payload: dict[str, Any]) -> tuple[bool, str]:
        gate = getattr(self._agent.market, "kkdate", None) or getattr(
            self._agent.market, "fqgate", None)
        if gate is None:
            return False, "行情网关客户端未注入"
        try:
            await gate.health()
            return True, ""
        except KKDateUnavailable as exc:
            return False, str(exc)
        except Exception as exc:  # 防御：探测本身异常也按离线处理，但要带上原因
            return False, str(exc)

    async def _op_trader(self, payload: dict[str, Any]) -> Any:
        method = getattr(self._agent.trader, str(payload["kind"]))
        return await method()

    async def _op_risk_check(self, payload: dict[str, Any]) -> Any:
        return self._agent.risk.check(
            side=str(payload["side"]), symbol=str(payload["symbol"]),
            amount=int(payload["amount"]), price=float(payload["price"]))

    async def _op_backtest(self, payload: dict[str, Any]) -> dict[str, Any]:
        # 行情归客户端、撮合归内核：两个边界各做各的，别在客户端重跑 backtrader
        _source, bars = await self._agent.market.klines(
            "USHA", str(payload["code"]), count=int(payload.get("count") or 250))
        return await _run_backtest(
            list(bars), str(payload.get("strategy") or "sma_cross"), 100000.0)

    async def _op_llm_ready(self, payload: dict[str, Any]) -> bool:
        llm = self._agent.llm
        return bool(llm is not None and llm.is_ready())

    async def _op_llm_chat(self, payload: dict[str, Any]) -> Any:
        return await self._agent.llm.chat(
            list(payload.get("messages") or []), tools=payload.get("tools"))


class RemoteAgentPorts:
    """内核侧 I/O：动作挂到作业上，等客户端取走并回填。"""

    def __init__(self, bridge: Any) -> None:
        self._bridge = bridge

    async def call(self, op: str, payload: dict[str, Any] | None = None) -> Any:
        reply = await self._bridge.request(op, dict(payload or {})) or {}
        if not isinstance(reply, dict):
            return reply
        handler = getattr(self, f"_reply_{op}", None)
        if handler is None:
            return reply
        return handler(reply)

    # --- 回填解包（异常在这里还原成本地类型，调用方不用分叉） -----------------

    @staticmethod
    def _reply_quote(reply: dict[str, Any]) -> tuple[str, Any]:
        if reply.get("unavailable"):
            raise MarketUnavailable(str(reply.get("error") or "行情不可用"))
        if reply.get("error"):
            raise RuntimeError(str(reply["error"]))
        return str(reply.get("source") or ""), reply.get("data")

    @staticmethod
    def _reply_klines(reply: dict[str, Any]) -> tuple[str, Any]:
        if reply.get("unavailable"):
            raise MarketUnavailable(str(reply.get("error") or "行情不可用"))
        if reply.get("error"):
            raise RuntimeError(str(reply["error"]))
        return str(reply.get("source") or ""), list(reply.get("bars") or [])

    @staticmethod
    def _reply_gate_health(reply: dict[str, Any]) -> tuple[bool, str]:
        return bool(reply.get("online")), str(reply.get("error") or "")

    @staticmethod
    def _reply_trader(reply: dict[str, Any]) -> Any:
        if reply.get("error"):
            raise RuntimeError(str(reply["error"]))
        if "raw" in reply:
            # 本进程返回的本来就是普通字典（测试桩/兼容层），原样还回去
            return reply["raw"]
        return TraderReply(ok=bool(reply.get("ok")),
                           envelope=dict(reply.get("envelope") or {}))

    @staticmethod
    def _reply_risk_check(reply: dict[str, Any]) -> Any:
        if reply.get("error"):
            raise RuntimeError(str(reply["error"]))
        # 与 ``RiskVerdict`` 同形：只有 allowed/code/reason，判定口径一致
        return SimpleNamespace(
            allowed=bool(reply.get("allowed")),
            code=str(reply.get("code") or ""),
            reason=str(reply.get("reason") or ""))

    @staticmethod
    def _reply_backtest(reply: dict[str, Any]) -> Any:
        if not reply.get("ok"):
            raise RuntimeError(str(reply.get("error") or "回测失败"))
        return reply.get("result")

    @staticmethod
    def _reply_llm_ready(reply: dict[str, Any]) -> bool:
        return bool(reply.get("ready"))

    @staticmethod
    def _reply_llm_chat(reply: dict[str, Any]) -> Any:
        if not reply.get("ok"):
            raise LlmError(str(reply.get("error") or "模型调用失败"))
        completion = LlmCompletion(
            content=str(reply.get("content") or ""),
            finish_reason=str(reply.get("finish_reason") or ""),
            usage=dict(reply.get("usage") or {}))
        for item in reply.get("tool_calls") or []:
            completion.tool_calls.append(ToolCallRequest(
                id=str(item.get("id") or ""),
                name=str(item.get("name") or ""),
                arguments=dict(item.get("arguments") or {})))
        return completion
