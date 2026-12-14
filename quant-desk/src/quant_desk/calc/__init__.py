"""确定性计算库（T1）。

对应计划：`docs/KK量化_Vibe-Research借鉴_P0实施计划.md` T1。

设计要点：

* 纯函数、无 I/O：序列由调用方读好传进来，文件身份（sha256）由调用方记账；
* 统一 ``CalcResult`` 信封：``ok`` / ``not_meaningful`` / ``error``，
  裸 ``None`` 与裸 ``0`` 在这里被明确区分；
* 金额单位按源原样传入，只在 ``units.to_base`` 换算，未知单位报错；
* 结果树禁止 inf / NaN，落盘前就拦住。

``calc`` 不依赖 ``data`` / ``clients``，可以被回测、风控、诊断、复盘共同调用。
"""
from __future__ import annotations

from .earnings import earnings_reaction, earnings_surprise
from .formulas import (
    consensus_dispersion,
    forward_cagr,
    forward_pe,
    growth_rate,
    pe_ttm_from_parts,
    percentile_rank,
    ratio,
)
from .result import (
    STATUS_ERROR,
    STATUS_NOT_MEANINGFUL,
    STATUS_OK,
    CalcError,
    CalcResult,
    calc_function,
    error,
    not_meaningful,
    ok,
)
from .series import (
    latest_quarter,
    qoq,
    quarterize,
    ttm_from_ytd,
    ttm_sum,
    ttm_yoy,
    ttm_yoy_from_ytd,
)
from .units import MONEY_UNITS, as_number, is_money_unit, to_base

__all__ = [
    "CALC_VERSION",
    "STATUS_OK", "STATUS_NOT_MEANINGFUL", "STATUS_ERROR",
    "CalcError", "CalcResult", "calc_function", "ok", "not_meaningful", "error",
    "MONEY_UNITS", "as_number", "is_money_unit", "to_base",
    "growth_rate", "ratio", "pe_ttm_from_parts", "forward_pe", "forward_cagr",
    "percentile_rank", "consensus_dispersion",
    "quarterize", "latest_quarter", "ttm_sum", "ttm_yoy", "qoq",
    "ttm_from_ytd", "ttm_yoy_from_ytd",
    "earnings_reaction", "earnings_surprise",
]

CALC_VERSION = "0.1.0"
