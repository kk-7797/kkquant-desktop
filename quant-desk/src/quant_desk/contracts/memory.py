"""记忆可视化契约（S3 / B3）。"""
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
