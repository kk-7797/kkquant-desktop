"""自定义策略的成交明细记录测试。

背景：用户/AI 生成的策略类一般不会写 notify_order，之前只有内置策略的
EquityRecorder 记成交，于是这类回测的 ``fills`` 恒为空 —— 净值、胜率都对，
但"费用结构"永远显示不可拆。这里锁住两条：
1) 自定义策略也能拿到逐笔成交（带日期、带佣金）；
2) 策略自己写了 notify_order 时，原逻辑仍然被调用，且成交不会重复记录。
"""
from __future__ import annotations

import math

import pytest

bt = pytest.importorskip("backtrader")

from quant_desk.backtest.engine import run_backtest, run_backtest_with_factory


def _bars(count: int = 300) -> list[dict]:
    rows = []
    price = 10.0
    for i in range(count):
        price = 10 + 2 * math.sin(i / 18.0) + 0.15 * math.sin(i / 3.0)
        rows.append({"date": f"2025-{(i // 20) + 1:02d}-{(i % 20) + 1:02d}",
                     "open": price, "high": price * 1.01,
                     "low": price * 0.99, "close": price, "volume": 100000})
    return rows


def _custom_factory(notify_calls: list | None = None):
    """写一个不碰 notify_order 的双均线策略（模拟 AI 生成代码）。"""

    class CustomSma(bt.Strategy):
        def __init__(self) -> None:
            self.fast = bt.ind.SMA(period=5)
            self.slow = bt.ind.SMA(period=20)

        def next(self) -> None:
            if not self.position and self.fast[0] > self.slow[0]:
                self.order_target_percent(target=0.95)
            elif self.position and self.fast[0] < self.slow[0]:
                self.close()

        def notify_order(self, order) -> None:  # 用户自己写的回调
            if notify_calls is not None:
                notify_calls.append(order.ref)

    return lambda _bt, **_kw: CustomSma


def test_custom_strategy_records_fills_with_date_and_commission():
    result = run_backtest_with_factory(
        _bars(), _custom_factory(), strategy_name="custom", commission=0.0003)

    fills = result["fills"]
    assert len(fills) > 0, "自定义策略没有成交明细，费用结构会退化成不可拆"
    assert all(f["date"] for f in fills), "成交必须带日期，否则印花税无法按年拆"
    assert result["cost_stats"]["trades"] == len(fills)
    assert result["cost_stats"]["fee"] > 0
    assert result["cost_stats"]["cost_total"] >= result["cost_stats"]["fee"]


def test_strategy_notify_order_still_called_and_no_double_record():
    calls: list[int] = []
    result = run_backtest_with_factory(
        _bars(), _custom_factory(calls), strategy_name="custom", commission=0.0003)

    assert calls, "包装层把策略自己的 notify_order 吞掉了"
    refs = [f["ref"] for f in result["fills"]]
    assert len(refs) == len(set(refs)), f"同一笔成交被记了多次：{refs}"
    assert result["cost_stats"]["trades"] == len(refs)


def test_builtin_strategy_fills_not_duplicated():
    result = run_backtest(_bars(), strategy="sma_cross", commission=0.00015)
    refs = [f["ref"] for f in result["fills"]]
    assert refs
    assert len(refs) == len(set(refs)), "内置策略成交被包装层重复记录"
    assert result["cost_stats"]["fee"] > 0
