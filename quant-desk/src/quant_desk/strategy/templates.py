"""策略模板生成器（方案 4.5.1 模板填充模式）。

内置策略模板，根据用户参数生成 backtrader 兼容的策略代码。
生成的代码必须通过 sandbox 校验才能保存。

每个模板返回 (code, explanation)：
- code: 可被 loader 加载的策略类代码
- explanation: 这条策略在赌什么（强制解释）
"""
from __future__ import annotations

from typing import Any

__all__ = ["TEMPLATES", "generate_from_template", "TemplateMeta"]


class TemplateMeta:
    name: str
    label: str
    description: str
    params: dict[str, dict[str, Any]]  # {param: {type, default, min, max, label}}

    def __init__(self, name, label, description, params):
        self.name = name
        self.label = label
        self.description = description
        self.params = params


TEMPLATES: dict[str, TemplateMeta] = {
    "sma_cross": TemplateMeta(
        name="sma_cross",
        label="双均线交叉",
        description="快均线上穿慢均线买入，下穿卖出。赌趋势延续。",
        params={
            "fast": {"type": "int", "default": 5, "min": 2, "max": 60, "label": "快线周期"},
            "slow": {"type": "int", "default": 20, "min": 5, "max": 120, "label": "慢线周期"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "rsi_reversal": TemplateMeta(
        name="rsi_reversal",
        label="RSI 反转",
        description="RSI 低于超卖线买入，高于超买线卖出。赌均值回归。",
        params={
            "period": {"type": "int", "default": 14, "min": 2, "max": 60, "label": "RSI 周期"},
            "oversold": {"type": "int", "default": 30, "min": 1, "max": 50, "label": "超卖线"},
            "overbought": {"type": "int", "default": 70, "min": 50, "max": 99, "label": "超买线"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "boll_breakout": TemplateMeta(
        name="boll_breakout",
        label="布林带突破",
        description="收盘价突破上轨买入，跌破中轨卖出。赌波动率突破后的趋势。",
        params={
            "period": {"type": "int", "default": 20, "min": 5, "max": 60, "label": "布林带周期"},
            "devfactor": {"type": "float", "default": 2.0, "min": 1.0, "max": 3.0, "label": "标准差倍数"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "macd_cross": TemplateMeta(
        name="macd_cross",
        label="MACD 金叉",
        description="MACD 金叉买入，死叉卖出。赌中期趋势。",
        params={
            "fast": {"type": "int", "default": 12, "min": 2, "max": 30, "label": "快线 EMA"},
            "slow": {"type": "int", "default": 26, "min": 5, "max": 60, "label": "慢线 EMA"},
            "signal": {"type": "int", "default": 9, "min": 2, "max": 30, "label": "信号线"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "kdj_reversal": TemplateMeta(
        name="kdj_reversal",
        label="KDJ 反转",
        description="J 值低于买入线买入，高于卖出线卖出。赌超买超卖后的均值回归。",
        params={
            "period": {"type": "int", "default": 9, "min": 3, "max": 60, "label": "KDJ 周期"},
            "k_smooth": {"type": "int", "default": 3, "min": 1, "max": 10, "label": "K 平滑"},
            "d_smooth": {"type": "int", "default": 3, "min": 1, "max": 10, "label": "D 平滑"},
            "j_buy": {"type": "float", "default": 5.0, "min": -50.0, "max": 50.0, "label": "J 买入线"},
            "j_sell": {"type": "float", "default": 80.0, "min": 50.0, "max": 150.0, "label": "J 卖出线"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
}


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
