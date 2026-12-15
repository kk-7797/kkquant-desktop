"""回测引擎（backtrader 封装）。

backtrader 是可选依赖（``pip install -e ".[backtest]"``），未安装时
``run_backtest`` 会抛 ``BacktestUnavailable`` 而不是 ImportError，
保证行情/交易主链路不受影响。

``offline_sample`` 是随包的确定性样例日线（PA-02 断网回测用）：它不依赖网络，
但所有经它跑出来的结果都必须标 ``market_source="offline_sample"``。
"""
from .cost_compare import COST_DRAG_NOTE, compare_cost_drag
from .engine import (
    STRATEGIES,
    BacktestUnavailable,
    detect_overfitting,
    run_backtest,
    run_backtest_with_factory,
    run_cross_section_backtest,
    run_param_sweep,
    run_portfolio_backtest,
)
from .offline_sample import (
    MARKET_SOURCE_OFFLINE,
    SAMPLE_MAX_BARS,
    is_sample_source,
    sample_klines,
)

__all__ = [
    "BacktestUnavailable", "run_backtest", "run_backtest_with_factory",
    "run_cross_section_backtest",
    "run_portfolio_backtest", "detect_overfitting", "run_param_sweep",
    "compare_cost_drag", "COST_DRAG_NOTE",
    "STRATEGIES",
    "MARKET_SOURCE_OFFLINE", "SAMPLE_MAX_BARS", "is_sample_source", "sample_klines",
]
