"""backtrader 回测封装：FQGate K 线 → 策略 → 绩效与净值曲线。

选 backtrader 而不是向量化引擎的理由：它与实盘同为**事件驱动**模型，
策略代码几乎可以直接搬到实盘信号侧，避免「回测一套、实盘另一套」的语义漂移。
"""
from __future__ import annotations

import itertools
import logging
from collections.abc import Callable
from typing import Any

from ..contracts.backtest import BacktestUnavailable

logger = logging.getLogger(__name__)


def _load_bt():
    try:
        import backtrader as bt  # noqa: PLC0415
        import pandas as pd  # noqa: PLC0415
    except ImportError as exc:
        # 把真实原因留在日志里（客户端、脚本、CI 都可能读到），给用户的文案只讲动作：
        # 打开设置点一键修复，而不是让他在桌面客户端里敲 pip。
        logger.warning("回测组件导入失败：%s: %s", type(exc).__name__, exc)
        name = getattr(exc, "name", "") or ""
        detail = f"（缺 {name}）" if name else ""
        raise BacktestUnavailable(
            f"本机回测组件不可用{detail}：backtrader / pandas 没能加载。"
            "请打开「设置 → 本机引擎」点「一键修复」，装好后回到这里重新点一次回测；"
            "历史回测记录不会受影响。"
        ) from exc
    return bt, pd


def _equity_mixin(bt: Any) -> Any:
    """所有策略共用的基类：逐 bar 记录真实净值与成交明细。

    净值必须在 ``next()`` 里取 ``broker.getvalue()``——这是唯一与实盘口径一致的
    做法；回测结束后再拿收盘价重放会漏掉手续费与部分成交。
    """

    class EquityRecorder(bt.Strategy):
        def __init__(self) -> None:
            self.equity: list[dict[str, Any]] = []
            self.fills: list[dict[str, Any]] = []

        def _record_equity(self) -> None:
            self.equity.append({
                "date": self.data.datetime.date(0).isoformat(),
                "value": round(float(self.broker.getvalue()), 2),
            })

    return EquityRecorder


def _fill_recorder(strategy_cls: Any) -> Any:
    """给任意策略补一层成交记录。

    自定义策略代码一般不会写 ``notify_order``，成交明细只有内置策略的
    EquityRecorder 记过；于是用户自己的策略跑回测时 ``fills`` 恒为空，
    费用结构只能显示"暂不可拆"（明明有成交）。这里用子类包一层：先记成交，
    再调用原策略自己的 ``notify_order``（如果它写了，不能被吞掉）。
    """

    base_notify = getattr(strategy_cls, "notify_order", None)

    class _FillRecorder(strategy_cls):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            if not isinstance(getattr(self, "fills", None), list):
                self.fills = []

        def notify_order(self, order: Any) -> None:
            if order.status in (order.Completed, order.Canceled, order.Margin,
                                order.Rejected):
                day = ""
                try:
                    if self.datas:
                        day = self.datas[0].datetime.date(0).isoformat()
                except Exception:  # noqa: BLE001 - 拿不到日期就留空，不阻断回测
                    day = ""
                self.fills.append({
                    "ref": order.ref,
                    "status": order.getstatusname(),
                    "is_buy": bool(order.isbuy()),
                    "size": order.executed.size,
                    "price": float(order.executed.price or 0),
                    "value": float(order.executed.value or 0),
                    "commission": float(order.executed.comm or 0),
                    # 带日期：费用要按年拆分（年度成本占盈利比例那块），只回最后 100 笔
                    # 给前端根本算不出分年数，所以聚合在引擎里做，这里只是留痕。
                    "date": day,
                })
            if base_notify is not None:
                base_notify(self, order)

    _FillRecorder.__name__ = f"{getattr(strategy_cls, '__name__', 'Strategy')}WithFills"
    return _FillRecorder


def _target_size(broker_cash: float, price: float, ratio: float = 0.95) -> int:
    """A 股整百股下单：按可用资金比例算出可买的最大整百股数。"""
    if price <= 0:
        return 0
    return int(broker_cash * ratio / price // 100 * 100)


def _sma_cross(bt: Any, fast: int = 5, slow: int = 20, ratio: float = 0.95) -> Any:
    base = _equity_mixin(bt)

    class SmaCross(base):  # type: ignore[misc,valid-type]
        params = dict(fast=fast, slow=slow, ratio=ratio)

        def __init__(self) -> None:
            super().__init__()
            self.fast_ma = bt.ind.SMA(self.data.close, period=self.p.fast)
            self.slow_ma = bt.ind.SMA(self.data.close, period=self.p.slow)
            self.crossover = bt.ind.CrossOver(self.fast_ma, self.slow_ma)
            self._bars = 0

        def next(self) -> None:
            self._bars += 1
            if not self.position:
                if self.crossover[0] > 0:
                    size = _target_size(self.broker.getcash(),
                                        self.data.close[0], self.p.ratio)
                    if size > 0:
                        self.buy(size=size)
            elif self.crossover[0] < 0:
                self.close()
            self._record_equity()

    return SmaCross


def _buy_and_hold(bt: Any, ratio: float = 0.95) -> Any:
    base = _equity_mixin(bt)

    class BuyAndHold(base):  # type: ignore[misc,valid-type]
        params = dict(ratio=ratio)

        def __init__(self) -> None:
            super().__init__()
            self.bought = False

        def next(self) -> None:
            if not self.bought and self.data.close[0] > 0:
                size = _target_size(self.broker.getcash(),
                                    self.data.close[0], self.p.ratio)
                if size > 0:
                    self.buy(size=size)
                    self.bought = True
            self._record_equity()

    return BuyAndHold


def _rsi_reversal(bt: Any, period: int = 14, oversold: int = 30,
                  overbought: int = 70, ratio: float = 0.95) -> Any:
    base = _equity_mixin(bt)

    class RsiReversal(base):  # type: ignore[misc,valid-type]
        params = dict(period=period, oversold=oversold,
                      overbought=overbought, ratio=ratio)

        def __init__(self) -> None:
            super().__init__()
            self.rsi = bt.ind.RSI_SMA(self.data.close, period=self.p.period)

        def next(self) -> None:
            if not self.position:
                if self.rsi[0] < self.p.oversold:
                    size = _target_size(self.broker.getcash(),
                                        self.data.close[0], self.p.ratio)
                    if size > 0:
                        self.buy(size=size)
            elif self.rsi[0] > self.p.overbought:
                self.close()
            self._record_equity()

    return RsiReversal


def _strategy_factory(name: str) -> Callable[..., Any]:
    table: dict[str, Callable[..., Any]] = {
        "sma_cross": _sma_cross,
        "buy_and_hold": _buy_and_hold,
        "rsi_reversal": _rsi_reversal,
        "kdj_reversal": _kdj_reversal,
    }
    if name not in table:
        raise ValueError(f"未知策略 '{name}'，可选：{', '.join(sorted(table))}")
    return table[name]


def _kdj_reversal(bt: Any, period: int = 9, k_smooth: int = 3,
                  d_smooth: int = 3, j_buy: float = 5.0,
                  j_sell: float = 80.0, ratio: float = 0.95) -> Any:
    """内置 KDJ 反转：J 值低于买入线买入、高于卖出线卖出（用于回测/参数扫描）。"""
    base = _equity_mixin(bt)

    class KDJ(bt.Indicator):
        lines = ("k", "d", "j")
        params = dict(period=period, k_smooth=k_smooth, d_smooth=d_smooth)

        def __init__(self) -> None:
            hh = bt.ind.Highest(self.data.high, period=self.p.period)
            ll = bt.ind.Lowest(self.data.low, period=self.p.period)
            rsv = (self.data.close - ll) / (hh - ll) * 100.0
            self.l.k = bt.ind.SMMA(rsv, period=self.p.k_smooth)
            self.l.d = bt.ind.SMMA(self.l.k, period=self.p.d_smooth)
            self.l.j = 3.0 * self.l.k - 2.0 * self.l.d

    class KdjReversal(base):  # type: ignore[misc,valid-type]
        params = dict(period=period, k_smooth=k_smooth, d_smooth=d_smooth,
                      j_buy=j_buy, j_sell=j_sell, ratio=ratio)

        def __init__(self) -> None:
            super().__init__()
            self.kdj = KDJ(self.data, period=self.p.period,
                           k_smooth=self.p.k_smooth, d_smooth=self.p.d_smooth)

        def next(self) -> None:
            if not self.position:
                if self.kdj.j[0] < self.p.j_buy:
                    size = _target_size(self.broker.getcash(),
                                        self.data.close[0], self.p.ratio)
                    if size > 0:
                        self.buy(size=size)
            elif self.kdj.j[0] > self.p.j_sell:
                self.close()
            self._record_equity()

    return KdjReversal


STRATEGIES = ("sma_cross", "buy_and_hold", "rsi_reversal", "kdj_reversal")


def _normalize_frame(pd: Any, klines: list[dict[str, Any]]) -> Any:
    """FQGate K 线 → backtrader 需要的 OHLCV DataFrame。"""
    df = pd.DataFrame(klines)
    date_col = next((c for c in ("date", "day", "time", "datetime", "Date")
                     if c in df.columns), None)
    if date_col is None:
        raise ValueError(f"K 线缺少日期列，实际列：{list(df.columns)}")
    df[date_col] = pd.to_datetime(df[date_col].astype(str), errors="coerce")
    df = df.dropna(subset=[date_col]).set_index(date_col).sort_index()

    wanted = ("open", "high", "low", "close", "volume")
    lower = {c.lower(): c for c in df.columns}
    present = {k: lower[k] for k in wanted if k in lower}
    if "close" not in present:
        raise ValueError(f"K 线缺少 close 列，实际列：{list(df.columns)}")

    out = df[[present[k] for k in present]].copy()
    out.columns = list(present.keys())
    for col in _DERIVED_COLUMNS:
        if col in df.columns:
            out[col] = df[col]
    for col in ("open", "high", "low"):
        if col not in out.columns:
            out[col] = out["close"]
    if "volume" not in out.columns:
        out["volume"] = 0.0
    out["openinterest"] = 0.0
    for col in ("open", "high", "low", "close", "volume", "openinterest"):
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)
    # P3b 派生线：有投递才建列；缺列由 DataFeed 保持 NaN，不能补 0。
    for col in _DERIVED_COLUMNS:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


_DERIVED_COLUMNS = ("limit_up", "limit_down", "limit_streak", "first_board",
                    "limit_broken", "limit_pct", "lot_size")


def _pandas_feed(bt: Any) -> Any:
    """带 P3b 派生线的 PandasData；列缺失时保持 NaN。"""
    class DerivedPandasData(bt.feeds.PandasData):
        lines = _DERIVED_COLUMNS
        params = tuple((col, -1) for col in _DERIVED_COLUMNS)

    return DerivedPandasData


def _price_curve(df: Any) -> list[dict[str, Any]]:
    """回测行情价格序列：给前端画「行情折线」，不是账户净值。

    分钟线保留到分钟（同一交易日会有多根 bar），日线只到日期。

    性能：原实现用 ``iterrows``，每格构造 365 个 Series（15 格共 5475 个），
    是 pandas 最慢的逐行遍历。改为直接遍历 index + close 列数组，结果逐位一致。
    """
    closes = df["close"].to_numpy()
    rows: list[dict[str, Any]] = []
    for idx, close in zip(df.index, closes):
        stamp = str(idx)
        if " " in stamp:
            label = stamp[:10] if stamp.split(" ", 1)[1].startswith("00:00:00") else stamp[:16]
        else:
            label = stamp[:10]
        rows.append({"date": label, "close": round(float(close), 4)})
    return rows


def _bars_of(data: Any) -> list[dict[str, Any]]:
    """兼容壳：既接受旧 ``klines`` 列表，也接受 P1 的 ``DataBundle``。

    回测的绩效计算只认 OHLCV 序列，bundle 里的 quality/manifest 不参与计算，
    所以这里只取 bars——保证存量调用结果逐位不变。
    """
    bars = getattr(data, "bars", data)
    return list(bars or [])


def run_backtest(
    klines: Any,
    *,
    strategy: str = "sma_cross",
    cash: float = 1_000_000.0,
    commission: float = 0.0003,
    _prepared_df: Any | None = None,
    **strategy_params: Any,
) -> dict[str, Any]:
    """在 FQGate K 线上跑一次回测，返回绩效摘要 + 净值曲线 + 成交明细。

    ``klines`` 直接接受 :meth:`FQGateClient.klines` 的返回（list[dict]），
    也接受 :class:`quant_desk.data.bundle.DataBundle`（取其中的 bars）。

    ``_prepared_df`` 为内部入口：参数扫描复用预规范化行情时用；普通调用不传。
    """
    bars = _bars_of(klines)
    bt, pd = _load_bt()
    if not bars and _prepared_df is None:
        raise ValueError("K 线数据为空，无法回测")

    factory = _strategy_factory(strategy)
    return _run_backtest_with_factory(
        bt, pd, bars, factory, cash=cash,
        commission=commission, strategy_name=strategy,
        _prepared_df=_prepared_df, **strategy_params)


def run_backtest_with_factory(
    klines: Any,
    factory: Callable[..., Any],
    *,
    strategy_name: str = "custom",
    cash: float = 1_000_000.0,
    commission: float = 0.0003,
    **strategy_params: Any,
) -> dict[str, Any]:
    """用自定义策略工厂跑回测（用于 AI 生成的策略代码）。

    ``factory`` 签名为 ``factory(bt, **params) -> 策略类``，
    与 :func:`_strategy_factory` 兼容。
    """
    bars = _bars_of(klines)
    bt, pd = _load_bt()
    if not bars:
        raise ValueError("K 线数据为空，无法回测")
    return _run_backtest_with_factory(
        bt, pd, bars, factory, cash=cash,
        commission=commission, strategy_name=strategy_name, **strategy_params)


def _run_backtest_with_factory(
    bt: Any, pd: Any, klines: list[dict[str, Any]],
    factory: Callable[..., Any], *,
    strategy_name: str, cash: float, commission: float,
    _prepared_df: Any | None = None,
    **strategy_params: Any,
) -> dict[str, Any]:
    """回测核心逻辑：工厂函数 → cerebro → 绩效计算。

    ``_prepared_df`` 是内部优化入口：参数扫描时 klines 相同、只有策略参数不同，
    可由调用方预规范化一次后复用，省掉逐格重复整理。单次回测不传时行为完全不变。
    """
    df = _prepared_df if _prepared_df is not None else _normalize_frame(pd, klines)

    cerebro = bt.Cerebro(stdstats=False)
    # 自定义策略不写 notify_order 也要有成交明细（费用结构靠它分项）
    cerebro.addstrategy(_fill_recorder(factory(bt, **strategy_params)))
    cerebro.adddata(_pandas_feed(bt)(dataname=df))
    cerebro.broker.setcash(cash)
    cerebro.broker.setcommission(commission=commission)
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name="trades")
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name="drawdown")
    # 用户代码写的策略类不一定自己 append equity；按日采样兜底，
    # 否则净值曲线为空 → 年化/夏普/卡玛一律算不出来（W5-4 的「判不了」）。
    cerebro.addanalyzer(bt.analyzers.TimeReturn, timeframe=bt.TimeFrame.Days, _name="daily")

    strat = cerebro.run()[0]
    final_value = float(cerebro.broker.getvalue())

    def _get(d: Any, *path: str, default: Any = 0) -> Any:
        cur: Any = d
        for key in path:
            if not isinstance(cur, dict):
                return default
            cur = cur.get(key)
            if cur is None:
                return default
        return cur

    trades = strat.analyzers.trades.get_analysis()
    dd = strat.analyzers.drawdown.get_analysis()
    total = int(_get(trades, "total", "total", default=0))
    won = int(_get(trades, "won", "total", default=0))
    lost = int(_get(trades, "lost", "total", default=0))

    equity = getattr(strat, "equity", [])
    if not equity:
        # 自定义策略工厂（用户代码）通常没有 self.equity，用逐日收益累乘还原净值曲线
        daily = getattr(strat.analyzers, "daily", None)
        rets = daily.get_analysis() if daily is not None else {}
        if rets:
            value = cash
            equity = []
            for day, ret in list(rets.items()):
                value *= 1 + float(ret)
                equity.append({"date": str(day)[:10], "value": round(value, 2)})
    fills = getattr(strat, "fills", [])
    metrics = _compute_extended_metrics(equity, fills, cash, len(df), won, lost)
    return {
        "strategy": strategy_name,
        "params": strategy_params,
        "initial_cash": cash,
        "final_value": round(final_value, 2),
        "pnl": round(final_value - cash, 2),
        "return_pct": round((final_value - cash) / cash * 100, 4) if cash else 0.0,
        "max_drawdown_pct": round(float(_get(dd, "max", "drawdown", default=0.0)), 4),
        "trades": {"total": total, "won": won, "lost": lost,
                   "win_rate": round(won / total * 100, 2) if total else 0.0},
        "fills": fills[-100:],
        "equity_curve": equity,
        "price_curve": _price_curve(df),
        "bars": len(df),
        # 前端两张新图需要的聚合结果。fills 上面只回最后 100 笔，这里的统计
        # 用**全量** fills 与整条净值曲线算，避免"图对数不对"。
        "monthly_returns": _monthly_returns(equity),
        "cost_stats": _cost_stats(equity, fills, cash, commission, final_value),
        **metrics,
    }

def run_cross_section_backtest(
    frames: dict[str, Any],
    factory: Callable[..., Any],
    *,
    strategy_name: str = "custom",
    cash: float = 1_000_000.0,
    commission: float = 0.0003,
    **strategy_params: Any,
) -> dict[str, Any]:
    """多标的横截面回测：每个标的挂一个 data feed，策略用 ``self.datas`` 遍历。

    只承诺回测：模拟/实盘运行器仍是单标的循环，门禁会按 mode 拒绝
    ``universe.cn``。至少需要 2 个有日线的标的，否则直接报错而不是跑一个
    假装横截面的单标的。
    """
    bt, pd = _load_bt()
    cleaned: dict[str, Any] = {}
    for symbol, bars in (frames or {}).items():
        rows = _bars_of(bars)
        if len(rows) < 2:
            continue
        cleaned[str(symbol)] = _normalize_frame(pd, rows)
    if len(cleaned) < 2:
        raise ValueError("横截面回测至少需要 2 个标的的日线（本地仓为空或标的不足）")

    cerebro = bt.Cerebro(stdstats=False)
    cerebro.addstrategy(_fill_recorder(factory(bt, **strategy_params)))
    for symbol, df in cleaned.items():
        cerebro.adddata(_pandas_feed(bt)(dataname=df), name=symbol)
    cerebro.broker.setcash(cash)
    cerebro.broker.setcommission(commission=commission)
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name="trades")
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name="drawdown")
    cerebro.addanalyzer(bt.analyzers.TimeReturn, timeframe=bt.TimeFrame.Days,
                        _name="daily")

    strat = cerebro.run()[0]
    final_value = float(cerebro.broker.getvalue())

    def _get(d: Any, *path: str, default: Any = 0) -> Any:
        cur: Any = d
        for key in path:
            if not isinstance(cur, dict):
                return default
            cur = cur.get(key)
            if cur is None:
                return default
        return cur

    trades = strat.analyzers.trades.get_analysis()
    dd = strat.analyzers.drawdown.get_analysis()
    total = int(_get(trades, "total", "total", default=0))
    won = int(_get(trades, "won", "total", default=0))
    lost = int(_get(trades, "lost", "total", default=0))

    equity = getattr(strat, "equity", [])
    if not equity:
        daily = getattr(strat.analyzers, "daily", None)
        rets = daily.get_analysis() if daily is not None else {}
        if rets:
            value = cash
            equity = []
            for day, ret in list(rets.items()):
                value *= 1 + float(ret)
                equity.append({"date": str(day)[:10],
                               "value": round(value, 2)})
    fills = getattr(strat, "fills", [])
    bar_count = max(len(df) for df in cleaned.values())
    metrics = _compute_extended_metrics(equity, fills, cash, bar_count, won, lost)
    return {
        "strategy": strategy_name,
        "params": strategy_params,
        "initial_cash": cash,
        "final_value": round(final_value, 2),
        "pnl": round(final_value - cash, 2),
        "return_pct": round((final_value - cash) / cash * 100, 4) if cash else 0.0,
        "max_drawdown_pct": round(float(_get(dd, "max", "drawdown", default=0.0)), 4),
        "trades": {"total": total, "won": won, "lost": lost,
                   "win_rate": round(won / total * 100, 2) if total else 0.0},
        "fills": fills[-100:],
        "equity_curve": equity,
        "bars": bar_count,
        "crossSection": True,
        "universe": list(cleaned),
        "universeSize": len(cleaned),
        "monthly_returns": _monthly_returns(equity),
        "cost_stats": _cost_stats(equity, fills, cash, commission, final_value),
        **metrics,
    }


def run_portfolio_backtest(
    klines_by_symbol: dict[str, list[dict[str, Any]]],
    weights: dict[str, float],
    *,
    strategy: str = "sma_cross",
    cash: float = 1_000_000.0,
    commission: float = 0.0003,
    **strategy_params: Any,
) -> dict[str, Any]:
    """多标的组合回测（方案 4.5）。

    对每个标的单独跑回测，按权重合并净值曲线，输出组合净值、相关性、资金分配。
    行业暴露简化为各标的的资金占比（按 weight 归一化）。
    """
    bt, pd = _load_bt()
    if not klines_by_symbol:
        raise ValueError("至少需要一个标的")
    total_weight = sum(weights.values())
    if total_weight <= 0:
        raise ValueError("权重之和必须为正")

    results: dict[str, dict[str, Any]] = {}
    for symbol, klines in klines_by_symbol.items():
        w = weights.get(symbol, 0)
        if w <= 0 or not klines:
            continue
        results[symbol] = run_backtest(
            klines, strategy=strategy, cash=cash * w / total_weight,
            commission=commission, **strategy_params)

    if not results:
        raise ValueError("没有有效标的可回测")

    # 合并净值曲线
    equity_series: dict[str, Any] = {}
    for symbol, res in results.items():
        curve = res.get("equity_curve", [])
        if curve:
            equity_series[symbol] = pd.Series(
                {p["date"]: p["value"] for p in curve})

    if equity_series:
        df = pd.DataFrame(equity_series).sort_index()
        norm_weights = {s: w / total_weight for s, w in weights.items() if s in df.columns}
        weight_series = pd.Series(norm_weights)
        portfolio_value = (df[list(weight_series.index)] * weight_series).sum(axis=1)
    else:
        portfolio_value = pd.Series()

    # 相关性矩阵
    returns = df.pct_change().dropna() if not df.empty else df
    correlation = returns.corr().round(4).to_dict() if not returns.empty else {}

    final_value = float(portfolio_value.iloc[-1]) if len(portfolio_value) else cash
    return {
        "strategy": strategy,
        "symbols": list(results.keys()),
        "weights": {s: round(w / total_weight * 100, 2) for s, w in weights.items()},
        "initial_cash": cash,
        "final_value": round(final_value, 2),
        "pnl": round(final_value - cash, 2),
        "return_pct": round((final_value - cash) / cash * 100, 4) if cash else 0.0,
        "correlation": correlation,
        "per_symbol": {s: {"final_value": r["final_value"],
                            "return_pct": r["return_pct"],
                            "max_drawdown_pct": r["max_drawdown_pct"],
                            "trades": r["trades"]["total"]}
                       for s, r in results.items()},
        "equity_curve": [{"date": str(d), "value": round(float(v), 2)}
                         for d, v in portfolio_value.items()],
    }

def _monthly_returns(equity: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按月末净值算月度收益率矩阵（年份 × 12 月），单位 %。

    首月没有"上月末"可比，留空而不是补 0——补 0 会被读成"这个月持平"。
    """
    month_end: dict[str, float] = {}
    order: list[str] = []
    for point in equity or []:
        day = str(point.get("date", ""))[:10]
        if len(day) < 7:
            continue
        ym = day[:7]
        try:
            value = float(point.get("value"))
        except (TypeError, ValueError):
            continue
        if ym not in month_end:
            order.append(ym)
        month_end[ym] = value

    if len(order) < 2:
        return []

    rows: dict[int, dict[str, Any]] = {}
    prev: float | None = None
    for ym in order:
        value = month_end[ym]
        ret = None if prev in (None, 0) else (value / prev - 1) * 100
        prev = value
        try:
            year, month = (int(x) for x in ym.split("-")[:2])
        except ValueError:
            continue
        row = rows.setdefault(year, {"year": year, "months": [None] * 12})
        row["months"][month - 1] = round(ret, 2) if ret is not None else None
    return [rows[y] for y in sorted(rows)]


def _cost_stats(equity: list[dict[str, Any]], fills: list[dict[str, Any]],
                cash: float, commission_rate: float,
                final_value: float) -> dict[str, Any]:
    """交易成本汇总：总量 + 分年 + 构成。

    口径分两类，必须分开标，否则"综合费率"会被当成真实扣费：
    - 真实扣费：佣金（backtrader broker 按 commission_rate 双边扣，净值里已经扣掉）
    - 模拟估算：印花税（按卖出额与 2023-08-28 前后税率）、滑点（双边万分 5）
    冲击成本本引擎不建模，固定 0 并写进注记，不编一个数上去。
    """
    completed = [f for f in fills or []
                 if str(f.get("status", "")).lower() == "completed"]
    initial = float(cash)
    net = final_value - initial
    fee = sum(float(f.get("commission") or 0) for f in completed)
    gross = net + fee

    turnover = sum(abs(float(f.get("value") or 0)) for f in completed)
    sell_value = sum(abs(float(f.get("value") or 0)) for f in completed
                     if not f.get("is_buy"))

    # 印花税：2023-08-28 之前卖出千 1，之后万 5（只对卖出双边中的卖出侧计）
    stamp = 0.0
    stamp_known = True
    for f in completed:
        if f.get("is_buy"):
            continue
        day = str(f.get("date", ""))[:10]
        if not day:
            stamp_known = False
            continue
        rate = 0.001 if day < "2023-08-28" else 0.0005
        stamp += abs(float(f.get("value") or 0)) * rate
    if not stamp_known:
        # 有成交没日期时按现行万 5 计，但要标明是估算
        stamp = sell_value * 0.0005

    # 滑点：双边万分 5。turnover 已经把买卖两侧都算进来，直接乘一次费率即可
    slippage = turnover * 0.0005
    cost_total = fee + stamp + slippage

    # 分年：净利按年末净值差，佣金按成交日期累加；毛利 = 净利 + 当年佣金
    year_ends: dict[int, float] = {}
    for point in equity or []:
        day = str(point.get("date", ""))[:10]
        if len(day) < 4:
            continue
        try:
            year = int(day[:4])
            value = float(point.get("value"))
        except (TypeError, ValueError):
            continue
        year_ends[year] = value  # 按日顺序覆盖，最后留下的就是年末

    fee_by_year: dict[int, float] = {}
    trades_by_year: dict[int, int] = {}
    for f in completed:
        day = str(f.get("date", ""))[:10]
        if len(day) < 4:
            continue
        try:
            year = int(day[:4])
        except ValueError:
            continue
        fee_by_year[year] = fee_by_year.get(year, 0.0) + float(f.get("commission") or 0)
        trades_by_year[year] = trades_by_year.get(year, 0) + 1

    by_year: list[dict[str, Any]] = []
    prev_end = initial
    for year in sorted(year_ends):
        end = year_ends[year]
        year_net = end - prev_end
        year_fee = fee_by_year.get(year, 0.0)
        year_gross = year_net + year_fee
        by_year.append({
            "year": year,
            "net": round(year_net, 2),
            "fee": round(year_fee, 2),
            "gross": round(year_gross, 2),
            # 毛利为负时比率没有意义，给 None 让前端显示"—"而不是负百分比
            "fee_ratio": round(year_fee / year_gross * 100, 2) if year_gross > 0 else None,
            "trades": trades_by_year.get(year, 0),
        })
        prev_end = end

    def _ratio(part: float) -> float:
        return round(part / cost_total * 100, 2) if cost_total else 0.0

    breakdown = [
        {"key": "commission", "label": "佣金（双边实扣）",
         "amount": round(fee, 2), "ratio": _ratio(fee), "source": "broker"},
        {"key": "stamp_tax", "label": "印花税（卖出侧，估算）",
         "amount": round(stamp, 2), "ratio": _ratio(stamp), "source": "model"},
        {"key": "slippage", "label": "滑点（双边万 5，估算）",
         "amount": round(slippage, 2), "ratio": _ratio(slippage), "source": "model"},
        {"key": "impact", "label": "冲击成本（未建模）",
         "amount": 0.0, "ratio": 0.0, "source": "model"},
    ]

    return {
        "initial_cash": round(initial, 2),
        "final_value": round(final_value, 2),
        "net_profit": round(net, 2),
        "gross_profit": round(gross, 2),
        "fee": round(fee, 2),
        "stamp_tax": round(stamp, 2),
        "slippage": round(slippage, 2),
        "cost_total": round(cost_total, 2),
        "cost_ratio": round(cost_total / gross * 100, 2) if gross > 0 else None,
        "fee_ratio": round(fee / gross * 100, 2) if gross > 0 else None,
        "turnover": round(turnover, 2),
        "sell_value": round(sell_value, 2),
        "trades": len(completed),
        "commission_rate": commission_rate,
        "by_year": by_year,
        "breakdown": breakdown,
        "notes": [
            f"佣金按 {commission_rate * 10000:.1f} 万分之双边实扣（交易日额 × 费率），净值里已经扣掉",
            "印花税按卖出额计算：2023-08-28 之前千分之一、之后万分之五，属估算口径",
            "滑点按成交额双边万分之五估算，未从净值扣除，只用于成本结构对比",
            "冲击成本本引擎不建模，固定 0",
        ],
    }



def _compute_extended_metrics(equity: list, fills: list, cash: float,
                              bars: int, won: int, lost: int) -> dict[str, Any]:
    """计算扩展绩效指标（方案 4.5.4 P1）。"""
    import numpy as np

    if len(equity) < 2 or bars < 1:
        # 净值曲线不足两点（或没有 K 线）：年化/夏普/卡玛是**算不出来**，不是"成绩为 0"。
        # 回 None 让下游显示"—"；回 0 会被读成真实业绩（W5-4）。
        return {"annualized_return": None, "sharpe_ratio": None,
                "calmar_ratio": None, "profit_loss_ratio": 0.0,
                "turnover_rate": 0.0, "max_consecutive_losses": 0}

    values = [p.get("value", cash) for p in equity]
    returns = np.diff(values) / np.array(values[:-1])
    metrics: dict[str, Any] = {}

    ann_return = (values[-1] / cash) ** (252 / bars) - 1 if cash > 0 else 0.0
    metrics["annualized_return"] = round(ann_return * 100, 4) if cash > 0 else None

    if len(returns) > 1 and np.std(returns) > 0:
        sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252)
        metrics["sharpe_ratio"] = round(float(sharpe), 4)
    else:
        # 没有波动（净值一条直线）时夏普无定义，不能写成 0
        metrics["sharpe_ratio"] = None

    max_dd = 0.0
    peak = values[0]
    for v in values:
        if v > peak:
            peak = v
        dd = (peak - v) / peak
        if dd > max_dd:
            max_dd = dd
    # 最大回撤为 0 时卡玛无定义（除零），同样回 None
    metrics["calmar_ratio"] = round(ann_return / max_dd, 4) if max_dd > 0 else None

    win_vals = [abs(f.get("value", 0)) for f in fills
                if f.get("status") == "completed" and f.get("value", 0) > 0]
    loss_vals = [abs(f.get("value", 0)) for f in fills
                 if f.get("status") == "completed" and f.get("value", 0) < 0]
    if win_vals and loss_vals:
        metrics["profit_loss_ratio"] = round(
            (sum(win_vals) / len(win_vals)) / (sum(loss_vals) / len(loss_vals)), 4)
    else:
        metrics["profit_loss_ratio"] = 0.0

    total_trade_value = sum(abs(f.get("value", 0)) for f in fills)
    metrics["turnover_rate"] = round(total_trade_value / (cash * bars) * 100, 4) if cash > 0 else 0.0

    max_consec = 0
    current = 0
    for f in fills:
        if f.get("status") == "completed" and f.get("value", 0) < 0:
            current += 1
            max_consec = max(max_consec, current)
        else:
            current = 0
    metrics["max_consecutive_losses"] = max_consec
    return metrics


def detect_overfitting(klines: list[dict[str, Any]], *,
                       strategy: str = "sma_cross",
                       cash: float = 1_000_000.0,
                       commission: float = 0.0003,
                       split_ratio: float = 0.7,
                       **params: Any) -> dict[str, Any]:
    """过拟合检测：样本内/样本外分割，比较两段表现差异（方案 4.5.4）。"""
    n = len(klines)
    split = int(n * split_ratio)
    if split < 30 or n - split < 10:
        return {"error": "样本不足，无法分割"}

    in_result = run_backtest(klines[:split], strategy=strategy,
                             cash=cash, commission=commission, **params)
    out_result = run_backtest(klines[split:], strategy=strategy,
                              cash=cash, commission=commission, **params)
    in_ret = in_result.get("return_pct", 0)
    out_ret = out_result.get("return_pct", 0)
    overfit_score = round(abs(in_ret - out_ret), 4)
    is_overfit = in_ret > 0 and out_ret < in_ret * 0.3
    return {
        "in_sample": {"bars": split, "return_pct": in_ret,
                       "max_drawdown_pct": in_result.get("max_drawdown_pct", 0),
                       "sharpe_ratio": in_result.get("sharpe_ratio", 0)},
        "out_sample": {"bars": n - split, "return_pct": out_ret,
                        "max_drawdown_pct": out_result.get("max_drawdown_pct", 0),
                        "sharpe_ratio": out_result.get("sharpe_ratio", 0)},
        "overfit_score": overfit_score,
        "is_overfit": is_overfit,
        "warning": "检测到过拟合：样本外收益远低于样本内" if is_overfit else "",
    }


SWEEP_NOTE = (
    "参数扫描回答的是「参数稍微换一下，结论还在不在」，不是「哪组参数最好」："
    "结果按网格顺序原样返回，不排序、不标最优——在同一段历史上挑出表现最好的那一格、"
    "再拿那组参数说事，正是过拟合本身。status=invalid 表示这一格参数本身不成立"
    "（如快线周期不短于慢线），status=error 表示这一格没跑出来；两种都留在网格里，不从结果里删。"
)

#: 每个内置策略各自的默认网格。不同策略的参数名不同，拿一张 fast/slow 网格套所有策略
#: 会得到「参数不被接受」的整盘空结果（这正是以前 ``except Exception: pass`` 掩盖掉的那种）。
DEFAULT_GRIDS: dict[str, dict[str, list[Any]]] = {
    "sma_cross": {"fast": [5, 10, 15], "slow": [20, 30, 40]},
    "rsi_reversal": {"oversold": [20, 30, 40], "overbought": [60, 70, 80]},
    "kdj_reversal": {"j_buy": [-10.0, 0.0, 5.0, 10.0],
                     "j_sell": [70.0, 80.0, 90.0, 100.0]},
    "buy_and_hold": {"ratio": [0.5, 0.8, 0.95]},
}

#: (策略, 低值参数, 高值参数, 不成立的说法)。低值参数不小于高值参数的格子本身不成立。
_PARAM_ORDER = (
    ("sma_cross", "fast", "slow", "快线周期不短于慢线"),
    ("rsi_reversal", "oversold", "overbought", "超卖线不低于超买线"),
    ("kdj_reversal", "j_buy", "j_sell", "J 值买入线不低于卖出线"),
)


def _invalid_reason(strategy: str, params: dict[str, Any]) -> str | None:
    """这一格参数本身是否成立。不成立就标 invalid，不靠裁剪网格取值去躲。"""
    for name, low_key, high_key, reason in _PARAM_ORDER:
        if name != strategy:
            continue
        low, high = params.get(low_key), params.get(high_key)
        if (isinstance(low, (int, float)) and isinstance(high, (int, float))
                and not isinstance(low, bool) and not isinstance(high, bool)
                and low >= high):
            return f"{reason}，这一格不成立"
    return None


def run_param_sweep(klines: list[dict[str, Any]], *,
                    strategy: str = "sma_cross",
                    cash: float = 1_000_000.0,
                    commission: float = 0.0003,
                    param_grid: dict[str, list] | None = None,
                    share_panel: bool = True,
                    ) -> dict[str, Any]:
    """参数扫描：把整张网格跑一遍，看结论稳不稳（方案 4.5.4）。

    返回的是**整张网格**加几个分布性概括，不是排名。调用方若要排序，那是调用方的选择；
    引擎这一层不给「最优」这种口径。

    ``share_panel``（默认 True）：整张网格复用同一份预规范化行情。两条路径结果逐位一致，
    保留 False 供基准 A/B 对比与回退。
    """
    # 显式传了网格就按传的来：空的网格要报错，不能悄悄换成默认网格再跑一遍
    grid = (DEFAULT_GRIDS.get(strategy) or DEFAULT_GRIDS["sma_cross"]
            if param_grid is None else param_grid)
    if not isinstance(grid, dict) or not grid:
        raise ValueError("参数网格必须是非空对象：{参数名: [取值...]}")
    keys = list(grid)
    for key in keys:
        values = grid[key]
        if not isinstance(values, (list, tuple)) or not values:
            raise ValueError(f"参数 {key} 的取值必须是非空数组")

    # 共享行情面板：整张网格的 klines 相同，只有策略参数不同。预先规范化一次，
    # 每格复用同一份 DataFrame，省掉逐格重复的 DataFrame 构造/日期解析/列规整。
    # 结果必须与逐格独立准备逐位一致（由 scripts/bench_param_sweep.py 的指纹校验）。
    # share_panel=False 走逐格独立准备，供基准 A/B 对比与回退。
    shared_df: Any | None = None
    if share_panel:
        bars = _bars_of(klines)
        _bt, pd = _load_bt()
        if not bars:
            raise ValueError("K 线数据为空，无法回测")
        shared_df = _normalize_frame(pd, bars)

    cells: list[dict[str, Any]] = []
    for combo in itertools.product(*[list(grid[k]) for k in keys]):
        params = dict(zip(keys, combo, strict=False))
        reason = _invalid_reason(strategy, params)
        if reason is not None:
            cells.append({"params": params, "status": "invalid", "reason": reason})
            continue
        try:
            r = run_backtest(klines, strategy=strategy, cash=cash,
                             commission=commission, _prepared_df=shared_df, **params)
        except (TypeError, ValueError) as exc:
            # 参数名/取值不被这一策略接受：这一格不成立，不是引擎坏了
            cells.append({"params": params, "status": "invalid",
                          "reason": f"参数不被这一策略接受：{exc}"})
            continue
        except Exception as exc:  # noqa: BLE001 —— 一格跑挂不影响其余格子，但必须留在结果里
            cells.append({"params": params, "status": "error",
                          "reason": f"{type(exc).__name__}"})
            continue
        cells.append({
            "params": params,
            "status": "ok",
            "reason": None,
            "return_pct": r.get("return_pct", 0),
            "max_drawdown_pct": r.get("max_drawdown_pct", 0),
            "sharpe_ratio": r.get("sharpe_ratio"),
            "win_rate": r.get("trades", {}).get("win_rate", 0),
            "final_value": r.get("final_value", 0),
        })

    returns = [float(cell["return_pct"]) for cell in cells
               if cell["status"] == "ok"
               and isinstance(cell.get("return_pct"), (int, float))
               and not isinstance(cell.get("return_pct"), bool)]
    ok = sum(1 for cell in cells if cell["status"] == "ok")
    invalid = sum(1 for cell in cells if cell["status"] == "invalid")
    error = sum(1 for cell in cells if cell["status"] == "error")
    return {
        "strategy": strategy,
        "grid": {key: list(grid[key]) for key in keys},
        "cells": cells,
        "summary": {
            "cells": len(cells),
            "ok": ok,
            "invalid": invalid,
            "error": error,
            "positive_share": (round(sum(1 for v in returns if v > 0) / len(returns), 4)
                               if returns else None),
            "return_min": round(min(returns), 4) if returns else None,
            "return_max": round(max(returns), 4) if returns else None,
            # complete = 没有因异常没跑出来的格子；invalid 是参数本身不成立，不算没跑完
            "complete": error == 0,
        },
        "note": SWEEP_NOTE,
    }
