"""策略请求模型（批次 C2：从 ``api/app.py`` 迁出，避免 app ↔ routers 循环）。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class StrategyGenerateRequest(BaseModel):
    """AI 生成策略入参（方案 4.5.1）。

    mode=template：用内置模板 + params 生成代码
    mode=free：直接使用传入的 code（通常由 Octop 生成）
    两种模式都会：沙箱校验 → 自动回测 → 保存。
    """
    mode: Literal["template", "free"] = "template"
    name: str = Field(..., min_length=1, max_length=100)
    description: str = ""
    template: str | None = Field(None, description="template 模式下的模板名")
    params: dict[str, Any] = Field(default_factory=dict)
    code: str | None = Field(None, description="free 模式下的策略代码")
    explanation: str = Field("", description="这条策略在赌什么")
    tags: list[str] = Field(default_factory=list)
    auto_backtest: bool = Field(True, description="是否自动跑回测")
    backtest_market: str = "USHA"
    backtest_code: str = "600000"
    backtest_count: int = 500
    source: Literal["octop", "web", "cli"] = "octop"


class StrategyControlRequest(BaseModel):
    """移动端/桌面代理的启停请求（路径 B）。"""

    action: Literal["start", "stop"]
    idempotency_key: str = Field(..., alias="idempotencyKey",
                                 min_length=1, max_length=128)
    source: str = Field("REMOTE_MOBILE", max_length=32)
    device_id: str | None = Field(None, alias="deviceId", max_length=128)
