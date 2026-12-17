"""因子研究请求模型（P2）：与回测请求同源的取数参数 + 因子参数。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class FactorRequest(BaseModel):
    """单因子检验请求。

    ``factor`` 取内置因子名（momentum/reversal/volatility/volume_ratio）；
    ``params`` 是因子自身参数（如 window）；``horizon`` 是预测未来收益的根数；
    ``layers`` / ``oos_window`` / ``oos_step`` 只被对应端点使用。
    """

    market: str = "USHA"
    code: str
    factor: str = "momentum"
    count: int = 500
    interval: str = "day"
    adjust: str = "forward"
    horizon: int = 5
    layers: int = 5
    oos_window: int = 40
    oos_step: int = 20
    params: dict[str, object] = Field(default_factory=dict)

