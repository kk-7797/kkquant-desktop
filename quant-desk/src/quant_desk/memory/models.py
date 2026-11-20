"""记忆可视化数据模型（方案 4.4）。

三类记忆：preference（偏好）/ lesson（复盘结论）/ incident（事故教训）。
每条记忆必须带来源（source + source_type），无来源的记忆不允许进入长期记忆。
incident 类只读不可删除——事故教训必须永久留痕。
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

__all__ = [
    "Memory", "MemoryCreate", "MemoryUpdate",
    "MemoryCategory", "SourceType",
]

MemoryCategory = Literal["preference", "lesson", "incident"]
SourceType = Literal["advice", "review", "incident", "manual"]


class MemoryCreate(BaseModel):
    category: MemoryCategory = Field(..., description="preference/lesson/incident")
    key: str = Field(..., min_length=1, description="记忆键，如 risk_preference")
    value: str = Field(..., description="记忆值")
    source: str = Field(..., description="来源标识，如 advice_id 或 review 日期")
    source_type: SourceType = Field("manual")


class MemoryUpdate(BaseModel):
    value: str | None = None
    expired: bool | None = None


class Memory(BaseModel):
    id: str
    category: str
    key: str
    value: str
    source: str
    source_type: str
    created_at: str
    updated_at: str
    expired: bool = False
