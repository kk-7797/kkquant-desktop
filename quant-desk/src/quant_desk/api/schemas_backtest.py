"""回测请求模型（批次 C2：从 ``api/app.py`` 迁出，避免 app ↔ routers 循环）。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class BacktestRequest(BaseModel):
    market: str = "USHA"
    code: str
    strategy: str = "sma_cross"
    count: int = 500
    interval: str = "day"
    adjust: str = "forward"
    cash: float = 1_000_000.0
    commission: float = 0.0003
    params: dict[str, Any] = Field(default_factory=dict)


class PortfolioSymbol(BaseModel):
    market: str = "USHA"
    code: str
    weight: float = Field(..., gt=0)


class PortfolioBacktestRequest(BaseModel):
    symbols: list[PortfolioSymbol] = Field(..., min_length=1)
    strategy: str = "sma_cross"
    count: int = 500
    interval: str = "day"
    adjust: str = "forward"
    cash: float = 1_000_000.0
    commission: float = 0.0003
    params: dict[str, Any] = Field(default_factory=dict)
