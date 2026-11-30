"""策略产品线数据模型（方案 4.5）。

策略是产品的第二维度——让用户的交易方法可积累、可验证、可复用。
状态流转：草稿→已验证→已上线→已停用（可回滚版本）。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, Field

__all__ = [
    "Strategy", "StrategyCreate", "StrategyUpdate",
    "StrategyVersion", "StrategyBacktest",
    "StrategyStatus", "SandboxCheckResult",
]

StrategyStatus = Literal["draft", "verified", "simulating", "live", "stopped"]


class StrategyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="策略名称")
    description: str = Field("", description="策略描述")
    code: str = Field(..., min_length=1, description="策略 Python 代码")
    params: dict[str, Any] = Field(default_factory=dict, description="策略参数")
    explanation: str = Field("", description="这条策略在赌什么（强制解释）")
    tags: list[str] = Field(default_factory=list)
    source: Literal["octop", "web", "cli"] = Field("octop")
    # 数据契约：不传就按 bar.daily 推断（存量策略零改动）。同时接受
    # snake_case 与 camelCase，前端无需为这一个字段改惯例。
    data_requirements: dict[str, Any] | None = Field(
        default=None,
        validation_alias=AliasChoices("data_requirements", "dataRequirements"))


class StrategyUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    code: str | None = None
    # params 默认按**增量合并**：只传 {fast:10} 不会把 template/assumptions 冲掉。
    # 真的要整块替换（例如换模板）时把 replace_params 置 True。
    params: dict[str, Any] | None = None
    replace_params: bool = False
    explanation: str | None = None
    tags: list[str] | None = None
    status: StrategyStatus | None = None
    # None = 不改契约；{} 也视为显式「回到默认推断」，与不传区分开
    data_requirements: dict[str, Any] | None = Field(
        default=None,
        validation_alias=AliasChoices("data_requirements", "dataRequirements"))


class Strategy(BaseModel):
    id: str
    name: str
    description: str = ""
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    status: StrategyStatus = "draft"
    version: int = 1
    explanation: str = ""
    tags: list[str] = Field(default_factory=list)
    source: str = "octop"
    created_at: str
    updated_at: str
    # 远程 STOP 前的状态与版本：START 时据此恢复，NULL 表示老数据（按 simulating 处理）
    status_before_stop: str | None = None
    version_before_stop: int | None = None
    # D3 转存前置：策略存储状态与云端身份。local_only 时 run_target 只能是 local。
    storage_state: Literal["local_only", "cloud_linked"] = "local_only"
    cloud_id: str | None = None
    rev: int = 0
    run_target: Literal["local", "cloud"] = "local"
    # 数据契约（来自 strategy_data_req，当前版本）；老库/未声明时是推断值
    data_requirements: dict[str, Any] = Field(default_factory=dict)


class StrategyVersion(BaseModel):
    strategy_id: str
    version: int
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    # 该版本保存时的数据契约：回滚代码时契约要跟着回去，否则 v3 的代码
    # 会拿着 v5 的数据声明跑
    data_requirements: dict[str, Any] = Field(default_factory=dict)


class StrategyBacktest(BaseModel):
    id: str
    strategy_id: str
    market: str
    code: str
    count: int
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class SandboxCheckResult(BaseModel):
    """沙箱校验结果。"""
    passed: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
