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


class CrossSectionRequest(BaseModel):
    """多标的横截面因子检验请求（P3 深化）。

    ``codes`` 至少 5 只才有横截面意义；逐只走与单标的相同的取数语义。
    """

    market: str = "USHA"
    codes: list[str]
    factor: str = "momentum"
    count: int = 500
    interval: str = "day"
    adjust: str = "forward"
    horizon: int = 5
    layers: int = 5
    params: dict[str, object] = Field(default_factory=dict)


class FactorCompareRequest(BaseModel):
    """同一标的多因子横向对比请求（P3 深化）。

    ``factors`` 留空表示对比全部内置因子；单个因子未知只会让该行带 error，
    不影响其他因子。
    """

    market: str = "USHA"
    code: str
    factors: list[str] = Field(default_factory=list)
    count: int = 500
    interval: str = "day"
    adjust: str = "forward"
    horizon: int = 5
    layers: int = 5
    oos_window: int = 40
    oos_step: int = 20
    params: dict[str, object] = Field(default_factory=dict)
