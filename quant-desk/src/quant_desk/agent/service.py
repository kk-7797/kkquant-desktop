"""Agent 句柄（S3 / B4）：对话编排归内核，I/O 由客户端执行。

``AgentService`` 没有持久状态，但它是一台「会反向驱动 I/O」的编排器：ReAct 循环里
每一步工具调用都要查行情、查账户、核风控、调模型。按 runner 的同一打法切：

- **编排与判定**（技能路由、ReAct 循环、建议卡片组装、白名单校验）跟着内核走；
- **I/O**（行情、受控端查询、风控核对、回测、模型调用）留在客户端，内核把动作挂到
  作业上，客户端 ``pump`` 取走、执行完 ``resume`` 回填，内核不反连 api。

inproc 模式不建作业：``AgentService`` 直接调本进程 I/O，行为与拆分前一致。
"""
from __future__ import annotations

from typing import Any

from ..kkcore.bridge import JobBridge
from .chat import AgentService
from .ports import RemoteAgentPorts

__all__ = ["AgentRuntime"]


class _RiskConfigView:
    """内核侧风控配置视图：判定在客户端 ``RiskGate``，配置值与 settings 同源。"""

    def __init__(self, cfg: Any) -> None:
        self.cfg = cfg


class AgentRuntime:
    """句柄 ``agent``：对话作业由客户端逐步驱动。"""

    def __init__(self, kernel: Any) -> None:
        self._bridge = JobBridge()
        self._agent = AgentService(
            market=None, trader=None, advice=kernel.advice(), backtest=None,
            risk=_RiskConfigView(kernel.settings.risk), strategy=None, llm=None,
            ports=RemoteAgentPorts(self._bridge))

    # --- 作业 ---------------------------------------------------------------

    def chat(self, message: str) -> dict[str, Any]:
        return {"job": self._bridge.spawn_once("chat", self._agent.chat(message))}

    def chat_guest(self, message: str) -> dict[str, Any]:
        return {"job": self._bridge.spawn_once("guest", self._agent.chat_guest(message))}

    async def pump(self, job_id: str) -> dict[str, Any]:
        return await self._bridge.pump(job_id)

    def resume(self, job_id: str, reply: Any) -> bool:
        return self._bridge.resume(job_id, reply)

    # --- 收尾 ---------------------------------------------------------------

    def shutdown(self) -> None:
        self._bridge.shutdown()

    def close(self) -> None:
        self.shutdown()
