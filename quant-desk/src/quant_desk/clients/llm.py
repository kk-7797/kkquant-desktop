"""LLM 传输层（S3 / B3）：OpenAI 兼容 ``/chat/completions`` 客户端。

只做网络传输与响应解析；工具白名单与 system prompt 属于私有编排，留在
``quant_desk.agent.llm_client``。客户端在 http 模式下需要替内核执行 LLM I/O，
因此这一层必须随客户端分发。
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..llm_config import LlmConfig

logger = logging.getLogger(__name__)

__all__ = ["LlmClient", "LlmCompletion", "ToolCallRequest", "LlmError"]


class LlmError(RuntimeError):
    """LLM 调用失败（网络/协议/格式），由上层决定是否降级到关键词路由。"""


@dataclass
class ToolCallRequest:
    """模型请求调用的一个工具。"""
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LlmCompletion:
    """一次模型回复。"""
    content: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    finish_reason: str = ""
    usage: dict[str, Any] = field(default_factory=dict)

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


class LlmClient:
    """OpenAI 兼容 chat/completions 客户端。"""

    def __init__(self, config: LlmConfig, timeout: float = 60.0) -> None:
        self.config = config
        self.timeout = timeout

    def is_ready(self) -> bool:
        return self.config.enabled and bool(self.config.api_key) and bool(self.config.base_url)

    async def chat(self, messages: list[dict[str, Any]],
                   tools: list[dict[str, Any]] | None = None) -> LlmCompletion:
        if not self.config.api_key:
            raise LlmError("未配置 API Key")
        if not self.config.base_url or not self.config.model:
            raise LlmError("base_url 或 model 未配置")

        url = self.config.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.ConnectError as exc:
            raise LlmError(f"连接失败：{exc}") from exc
        except httpx.TimeoutException as exc:
            raise LlmError(f"请求超时（{self.timeout:.0f}s）") from exc
        except Exception as exc:  # noqa: BLE001
            raise LlmError(f"{type(exc).__name__}: {exc}") from exc

        if resp.status_code != 200:
            raise LlmError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        try:
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            raise LlmError(f"响应不是合法 JSON：{exc}") from exc

        try:
            choice = data["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmError(f"响应缺少 choices[0].message：{data!r:.300}") from exc

        completion = LlmCompletion(
            content=msg.get("content") or "",
            finish_reason=choice.get("finish_reason") or "",
            usage=data.get("usage") or {},
        )
        for raw in msg.get("tool_calls") or []:
            try:
                fn = raw["function"]
                name = fn["name"]
                raw_args = fn.get("arguments") or "{}"
                arguments = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                logger.warning("跳过格式异常的 tool_call: %r (%s)", raw, exc)
                continue
            completion.tool_calls.append(ToolCallRequest(
                id=raw.get("id") or "", name=name, arguments=arguments,
            ))
        return completion
