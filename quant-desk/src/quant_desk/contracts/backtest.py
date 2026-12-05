"""回测契约（S3 / B3）。"""
from __future__ import annotations

__all__ = ["BacktestUnavailable", "MARKET_SOURCE_OFFLINE"]

MARKET_SOURCE_OFFLINE = "offline_sample"


class BacktestUnavailable(RuntimeError):
    """未安装 backtrader / pandas。

    ``code`` / ``status_code`` 是跨界通道的约定（同 ``StrategyControlError``）：
    kkcore 的 ``/v1/rpc`` 靠它们把「回测后端缺失」原样回传，客户端才能继续回 501，
    而不是被当成未知异常变成 500。
    """

    code = "backtest_unavailable"
    status_code = 501
