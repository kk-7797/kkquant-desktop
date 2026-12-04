"""模拟盘成本口径守护测试。

固化既有设计口径（非缺陷，防止后续误改）：
- ``avg_cost`` 为不含费用的成交均价，买入费用单独累计进 ``buy_fees``；
- 买入现金扣减 = 成交金额 + 佣金 + 过户费；
- 卖出现金增加 = 成交金额 − 佣金 − 印花税 − 过户费；
- 卖出已实现盈亏扣除买入费用按比例摊销，且与现金净变动一致。
"""
from __future__ import annotations

import pytest

from quant_desk.paper_trading import PaperTradingAccount


def _account() -> PaperTradingAccount:
    # storage_path=None：纯内存账本，不落盘、不读节假日文件
    return PaperTradingAccount(storage_path=None)


def test_buy_avg_cost_excludes_commission():
    acct = _account()
    result = acct.buy("600000", 100, 10.0)

    assert result["ok"] is True
    pos = acct.positions["600000"]
    # 成交均价不含费用：100 股 @10.0 = 1000.00，佣金最低 5.00 + 过户费 0.01
    assert pos.avg_cost == pytest.approx(10.0)
    assert pos.buy_fees == pytest.approx(5.01)
    # 现金扣减 = 成交金额 + 佣金 + 过户费
    assert acct.cash == pytest.approx(1_000_000.00 - 1000.00 - 5.01)

    trade = acct.trades[-1]
    assert trade.side == "buy"
    assert trade.cost == pytest.approx(5.01)
    assert trade.commission == pytest.approx(5.00)
    assert trade.transfer_fee == pytest.approx(0.01)
    assert trade.stamp_duty == pytest.approx(0.00)
    assert trade.pnl is None


def test_averaged_avg_cost_still_excludes_commission_on_add():
    acct = _account()
    acct.buy("600000", 100, 10.0)
    acct.buy("600000", 100, 20.0)

    pos = acct.positions["600000"]
    # 加权均价只按成交金额：(1000 + 2000) / 200 = 15.00，两次费用不计入
    assert pos.avg_cost == pytest.approx(15.00)
    assert pos.buy_fees == pytest.approx(10.03)
    # 两笔各 5.00 最低佣金 + 过户费 0.01 / 0.02
    assert acct.cash == pytest.approx(1_000_000.00 - 1005.01 - 2005.02)


def test_sell_realized_pnl_matches_cash_change():
    acct = _account()
    acct.buy("600000", 100, 10.0)
    acct.settle_day()  # T+1 解锁当日买入
    result = acct.sell("600000", 100, 11.0)

    assert result["ok"] is True
    trade = acct.trades[-1]
    # 卖出：value=1100，佣金 max(1100*0.0003, 5)=5.00，印花税 1100*0.001=1.10，
    # 过户费 1100*0.00001=0.01
    assert trade.side == "sell"
    assert trade.cost == pytest.approx(5.00 + 1.10 + 0.01)
    assert trade.commission == pytest.approx(5.00)
    assert trade.stamp_duty == pytest.approx(1.10)
    assert trade.transfer_fee == pytest.approx(0.01)
    # 已实现盈亏 = (11-10)*100 − 卖佣 5.00 − 印花 1.10 − 过户 0.01
    #               − 买入费用摊销 5.01 = 88.88
    assert trade.pnl == pytest.approx(88.88)

    # 现金净变动应等于已实现盈亏：−1005.01（买入） + 1093.89（卖出净额） = 88.88
    assert acct.cash == pytest.approx(1_000_000.00 + 88.88)
    assert acct.positions == {}
