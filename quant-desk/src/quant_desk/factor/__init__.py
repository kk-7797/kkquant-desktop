"""因子研究工具链（P2）：内置因子 + IC/IR + 分层回测 + 滚动样本外。

纯计算、无 I/O：与 ``calc`` 同一纪律，输入 K 线输出 dict，失败带 ``error`` 字段显性返回。
因子值只用当根及之前的数据，杜绝前视；不撮合、不算净值——要真实成交走 backtest。
"""
from __future__ import annotations

from .analysis import (
    factor_report,
    future_returns,
    ic_analysis,
    layered_backtest,
    rolling_oos,
    spearman,
)
from .compare import factor_compare
from .cross_section import (
    cross_section_report,
    cross_sectional_ic,
    cross_sectional_layered,
)
from .definitions import (
    FACTORS,
    FactorSpec,
    factor_momentum,
    factor_names,
    factor_reversal,
    factor_volatility,
    factor_volume_ratio,
    get_factor,
    register,
)

__all__ = [
    "FACTORS", "FactorSpec", "factor_names", "get_factor", "register",
    "factor_momentum", "factor_reversal", "factor_volatility", "factor_volume_ratio",
    "future_returns", "spearman", "ic_analysis", "layered_backtest",
    "rolling_oos", "factor_report", "factor_compare",
    "cross_sectional_ic", "cross_sectional_layered", "cross_section_report",
]
