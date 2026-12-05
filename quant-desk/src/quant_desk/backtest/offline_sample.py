"""随包离线样例行情（PA-02 游客态断网回测用）。

为什么要"生成"而不是"存文件"
------------------------------
产品口径要求「样例数据随包」，但把几百根 K 线写成 JSON 需要挑标的、挑区间、还要保证
入库后不被误当真实行情。这里用**确定性伪随机**按 (market, code) 生成一段日线：

- 同一个标的每次生成的结果完全一致（种子只取 market:code 的哈希），
  所以"同一条策略今天跑和明天跑结果不同"这种噪音不会出现；
- 数值形态接近 A 股日线（有趋势、有波动、有成交量），四个模板策略都能跑出成交；
- 不依赖网络、不依赖 pandas/backtrader 之外的东西。

这些数字**不是真实行情**。调用方必须把 ``market_source="offline_sample"`` 一路带到
接口返回和解释文案里，不许让用户把它读成实盘结论。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import random
from typing import Any

from ..contracts.backtest import MARKET_SOURCE_OFFLINE

SAMPLE_MAX_BARS = 500
_ANCHOR = _dt.date(2025, 12, 31)


def _business_days(count: int) -> list[str]:
    """从固定锚点往前数 count 个工作日（跳过周末；不处理节假日）。"""
    dates: list[str] = []
    day = _ANCHOR
    while len(dates) < count:
        if day.weekday() < 5:
            dates.append(day.isoformat())
        day -= _dt.timedelta(days=1)
    return list(reversed(dates))


def sample_klines(market: str, code: str, count: int = 250) -> list[dict[str, Any]]:
    """生成 count 根确定性样例日线（OHLCV，日期升序）。"""
    count = max(30, min(int(count or 250), SAMPLE_MAX_BARS))
    seed = int(hashlib.sha256(f"{market}:{code}".encode()).hexdigest()[:12], 16)
    rng = random.Random(seed)

    price = 6.0 + (seed % 1200) / 100.0          # 6.00 ~ 17.99，按标的固定
    bars: list[dict[str, Any]] = []
    for date in _business_days(count):
        gap = rng.gauss(0.0, 0.006)               # 隔夜跳空
        open_ = price * (1.0 + gap)
        drift = 0.0004 + rng.gauss(0.0, 0.017)    # 日内漂移
        close = open_ * (1.0 + drift)
        span = abs(rng.gauss(0.0, 0.012))
        high = max(open_, close) * (1.0 + span)
        low = min(open_, close) * (1.0 - span)
        volume = int(300_000 + rng.random() * 1_200_000)
        bars.append({
            "date": date,
            "open": round(open_, 2),
            "high": round(high, 2),
            "low": round(low, 2),
            "close": round(close, 2),
            "volume": volume,
        })
        price = close
    return bars


def is_sample_source(source: str | None) -> bool:
    return (source or "") == MARKET_SOURCE_OFFLINE


__all__ = ["MARKET_SOURCE_OFFLINE", "SAMPLE_MAX_BARS", "is_sample_source",
           "sample_klines"]
