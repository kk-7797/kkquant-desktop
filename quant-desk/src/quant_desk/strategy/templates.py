"""策略模板生成器（方案 4.5.1 模板填充模式）。

内置策略模板，根据用户参数生成 backtrader 兼容的策略代码。
生成的代码必须通过 sandbox 校验才能保存。

每个模板返回 (code, explanation)：
- code: 可被 loader 加载的策略类代码
- explanation: 这条策略在赌什么（强制解释）
"""
from __future__ import annotations

from typing import Any

from ..contracts.strategy import TEMPLATES, TemplateMeta

__all__ = ["TEMPLATES", "generate_from_template", "TemplateMeta"]


def generate_from_template(template_name: str,
                           params: dict[str, Any] | None = None
                           ) -> tuple[str, str]:
    """根据模板名 + 参数生成策略代码与解释。

    返回 (code, explanation)。
    """
    if template_name not in TEMPLATES:
        raise ValueError(f"未知模板 '{template_name}'，可选：{list(TEMPLATES)}")

    meta = TEMPLATES[template_name]
    p = {k: v["default"] for k, v in meta.params.items()}
    if params:
        for k, v in params.items():
            if k in p:
                p[k] = v

    generators = {
        "sma_cross": _gen_sma_cross,
        "rsi_reversal": _gen_rsi_reversal,
        "boll_breakout": _gen_boll_breakout,
        "macd_cross": _gen_macd_cross,
        "kdj_reversal": _gen_kdj_reversal,
    }
    code = generators[template_name](**p)
    explanation = f"{meta.description}（参数：{', '.join(f'{k}={v}' for k, v in p.items())}）"
    return code, explanation


def _target_size_code() -> str:
    return '''def _target_size(cash, price, ratio):
    if price <= 0:
        return 0
    return int(cash * ratio / price // 100 * 100)
'''


def _gen_sma_cross(fast=5, slow=20, ratio=0.95) -> str:
    return f'''{_target_size_code()}

class SmaCross(bt.Strategy):
    params = dict(fast={fast}, slow={slow}, ratio={ratio})

    def __init__(self):
        self.fast_ma = bt.ind.SMA(self.data.close, period=self.p.fast)
        self.slow_ma = bt.ind.SMA(self.data.close, period=self.p.slow)
        self.crossover = bt.ind.CrossOver(self.fast_ma, self.slow_ma)

    def next(self):
        if not self.position:
            if self.crossover[0] > 0:
                size = _target_size(self.broker.getcash(), self.data.close[0], self.p.ratio)
                if size > 0:
                    self.buy(size=size)
        elif self.crossover[0] < 0:
            self.close()
'''


def _gen_rsi_reversal(period=14, oversold=30, overbought=70, ratio=0.95) -> str:
    return f'''{_target_size_code()}

class RsiReversal(bt.Strategy):
    params = dict(period={period}, oversold={oversold}, overbought={overbought}, ratio={ratio})

    def __init__(self):
        self.rsi = bt.ind.RSI_SMA(self.data.close, period=self.p.period)

    def next(self):
        if not self.position:
            if self.rsi[0] < self.p.oversold:
                size = _target_size(self.broker.getcash(), self.data.close[0], self.p.ratio)
                if size > 0:
                    self.buy(size=size)
        elif self.rsi[0] > self.p.overbought:
            self.close()
'''


def _gen_boll_breakout(period=20, devfactor=2.0, ratio=0.95) -> str:
    return f'''{_target_size_code()}

class BollBreakout(bt.Strategy):
    params = dict(period={period}, devfactor={devfactor}, ratio={ratio})

    def __init__(self):
        self.boll = bt.ind.BollingerBands(self.data.close, period=self.p.period, devfactor=self.p.devfactor)

    def next(self):
        if not self.position:
            if self.data.close[0] > self.boll.top[0]:
                size = _target_size(self.broker.getcash(), self.data.close[0], self.p.ratio)
                if size > 0:
                    self.buy(size=size)
        elif self.data.close[0] < self.boll.mid[0]:
            self.close()
'''


def _gen_macd_cross(fast=12, slow=26, signal=9, ratio=0.95) -> str:
    return f'''{_target_size_code()}

class MacdCross(bt.Strategy):
    params = dict(fast={fast}, slow={slow}, signal={signal}, ratio={ratio})

    def __init__(self):
        self.macd = bt.ind.MACD(self.data.close, period_me1=self.p.fast,
                                period_me2=self.p.slow, period_signal=self.p.signal)

    def next(self):
        if not self.position:
            if self.macd.macd[0] > self.macd.signal[0] and self.macd.macd[-1] <= self.macd.signal[-1]:
                size = _target_size(self.broker.getcash(), self.data.close[0], self.p.ratio)
                if size > 0:
                    self.buy(size=size)
        elif self.macd.macd[0] < self.macd.signal[0] and self.macd.macd[-1] >= self.macd.signal[-1]:
            self.close()
'''


def _gen_kdj_reversal(period=9, k_smooth=3, d_smooth=3,
                      j_buy=5.0, j_sell=80.0, ratio=0.95) -> str:
    return f'''{_target_size_code()}

class KDJ(bt.Indicator):
    lines = ('k', 'd', 'j')
    params = dict(period={period}, k_smooth={k_smooth}, d_smooth={d_smooth})

    def __init__(self):
        hh = bt.ind.Highest(self.data.high, period=self.p.period)
        ll = bt.ind.Lowest(self.data.low, period=self.p.period)
        rsv = (self.data.close - ll) / (hh - ll) * 100.0
        self.l.k = bt.ind.SMMA(rsv, period=self.p.k_smooth)
        self.l.d = bt.ind.SMMA(self.l.k, period=self.p.d_smooth)
        self.l.j = 3.0 * self.l.k - 2.0 * self.l.d

class KdjReversal(bt.Strategy):
    params = dict(period={period}, k_smooth={k_smooth}, d_smooth={d_smooth},
                  j_buy={j_buy}, j_sell={j_sell}, ratio={ratio})

    def __init__(self):
        self.kdj = KDJ(self.data, period=self.p.period,
                       k_smooth=self.p.k_smooth, d_smooth=self.p.d_smooth)

    def next(self):
        if not self.position:
            if self.kdj.j[0] < self.p.j_buy:
                size = _target_size(self.broker.getcash(), self.data.close[0], self.p.ratio)
                if size > 0:
                    self.buy(size=size)
        elif self.kdj.j[0] > self.p.j_sell:
            self.close()
'''
