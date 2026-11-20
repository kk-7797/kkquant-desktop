"""W5-4：净值曲线不足 / 无波动 / 无回撤时，扩展指标必须回 None，不能回 0。

回 0 会被前端与解释层当成"真实成绩"读（夏普 0、年化 0%），而这三种情况下这几项
本来就无定义。守三件事：
1. 曲线不足两点 → 年化/夏普/卡玛全是 None；
2. 曲线够长但一条直线（无波动）→ 夏普 None，年化/卡玛照算；
3. 曲线有波动但从未回撤（单调上涨）→ 卡玛 None（除零），夏普正常。
"""
from quant_desk.backtest.engine import _compute_extended_metrics


def equity(values):
    return [{"value": float(v)} for v in values]


def test_insufficient_curve_returns_none():
    m = _compute_extended_metrics(equity([]), [], 1_000_000.0, bars=250, won=0, lost=0)
    assert m["annualized_return"] is None
    assert m["sharpe_ratio"] is None
    assert m["calmar_ratio"] is None
    # 盈亏比/换手/连亏确实为 0，保持数值
    assert m["profit_loss_ratio"] == 0.0
    assert m["turnover_rate"] == 0.0

    m1 = _compute_extended_metrics(equity([1_000_000.0]), [], 1_000_000.0, bars=250, won=0, lost=0)
    assert m1["annualized_return"] is None
    assert m1["sharpe_ratio"] is None
    assert m1["calmar_ratio"] is None

    m0 = _compute_extended_metrics(equity([1_000_000.0, 1_001_000.0]), [], 1_000_000.0,
                                   bars=0, won=0, lost=0)
    assert m0["annualized_return"] is None
    assert m0["sharpe_ratio"] is None


def test_flat_curve_sharpe_is_none_not_zero():
    m = _compute_extended_metrics(equity([1_000_000.0] * 30), [], 1_000_000.0,
                                  bars=250, won=0, lost=0)
    assert m["sharpe_ratio"] is None
    assert m["calmar_ratio"] is None       # 从未回撤，卡玛无定义
    assert m["annualized_return"] == 0.0   # 年化确实是 0%，这个是真值


def test_monotonic_rise_has_no_calmar_but_keeps_sharpe():
    values = [1_000_000.0 + i * 1000 for i in range(30)]
    m = _compute_extended_metrics(equity(values), [], 1_000_000.0, bars=250, won=0, lost=0)
    assert m["calmar_ratio"] is None       # 最大回撤 0 → 卡玛无定义
    assert m["sharpe_ratio"] is not None   # 有波动，夏普算得出来
    assert m["annualized_return"] is not None


def test_normal_curve_computes_all_three():
    values = [1_000_000.0, 1_010_000.0, 980_000.0, 1_020_000.0, 990_000.0]
    m = _compute_extended_metrics(equity(values), [], 1_000_000.0, bars=250, won=0, lost=0)
    assert isinstance(m["annualized_return"], float)
    assert isinstance(m["sharpe_ratio"], float)
    assert isinstance(m["calmar_ratio"], float)
