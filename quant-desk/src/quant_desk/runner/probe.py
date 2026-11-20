"""策略信号探测：窗口重放最新 K 线，捕获最后一根 bar 的买卖信号。

设计原则与回测引擎一致：同一份策略代码、同一个 backtrader 事件驱动模型，
「回测一套、实盘另一套」的语义漂移被压到最小——这里只多了一步
「只取最新 bar 的成交」作为可执行信号。
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from ..backtest.engine import BacktestUnavailable, _load_bt, _normalize_frame

__all__ = ["probe_last_bar_signals", "SignalProbeError"]

logger = logging.getLogger(__name__)


class SignalProbeError(RuntimeError):
    """信号探测失败（依赖缺失 / K 线异常 / 策略代码执行报错）。"""


def probe_last_bar_signals(factory: Callable[..., Any],
                           klines: list[dict[str, Any]],
                           *,
                           cash: float = 10_000_000.0,
                           commission: float = 0.0003) -> list[dict[str, Any]]:
    """在历史窗口上重放策略，返回最后一根 bar 触发的信号。

    返回元素：``{"side": "buy"|"sell", "qty": int, "price": float}``。
    qty/price 取自窗口内撮合结果，仅用于展示；实际下单数量由 RunManager
    按运行资金重新计算。窗口内给大额现金，避免用户策略因现金不足被
    broker 拒单导致信号丢失（Margin/Rejected 不算 Completed）。
    """
    bt, pd = _load_bt()
    if not klines:
        raise SignalProbeError("K 线数据为空，无法生成信号")

    df = _normalize_frame(pd, klines)
    if len(df) < 2:
        raise SignalProbeError("K 线数据不足（<2 根），无法生成信号")
    last_date = df.index[-1].date().isoformat()

    base_cls = factory(bt)

    class _Probe(base_cls):  # type: ignore[misc,valid-type]
        """包装用户策略类：记录每次订单回调发生时的 bar 日期。"""

        def __init__(self) -> None:
            super().__init__()
            self.probe_orders: list[dict[str, Any]] = []

        def notify_order(self, order) -> None:  # noqa: ANN001 - backtrader 无类型
            try:
                self.probe_orders.append({
                    "date": self.data.datetime.date(0).isoformat(),
                    "status": order.getstatusname(),
                    "is_buy": bool(order.isbuy()),
                    "size": abs(int(order.executed.size or 0)),
                    "price": float(order.executed.price or 0),
                })
            except Exception as exc:  # noqa: BLE001 - 探测不干扰策略语义
                logger.debug("信号探测记录订单失败：%s", exc)
            # 用户策略可能自己实现了 notify_order（跟踪委托/撤单重试）。
            # 探测包装必须把回调透传下去，否则实盘信号与回测语义分叉。
            super().notify_order(order)

    cerebro = bt.Cerebro(stdstats=False)
    cerebro.addstrategy(_Probe)
    cerebro.adddata(bt.feeds.PandasData(dataname=df))
    cerebro.broker.setcash(cash)
    cerebro.broker.setcommission(commission=commission)
    try:
        strat = cerebro.run()[0]
    except BacktestUnavailable:
        raise
    except Exception as exc:
        raise SignalProbeError(f"策略在窗口数据上执行失败：{exc}") from exc

    signals: list[dict[str, Any]] = []
    for o in getattr(strat, "probe_orders", []):
        if (o["date"] == last_date and o["status"] == "Completed"
                and o["size"] > 0):
            signals.append({
                "side": "buy" if o["is_buy"] else "sell",
                "qty": int(o["size"]),
                "price": float(o["price"]),
            })
    return signals
