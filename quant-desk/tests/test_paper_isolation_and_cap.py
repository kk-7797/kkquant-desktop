"""模拟盘归属隔离 + 累计建仓上限（2026-11-27 链路体检修复的回归）。"""
from pathlib import Path

import pytest

from quant_desk.paper_trading import PaperAccountBook, PaperTradingAccount
from quant_desk.runner.manager import RunManager
from quant_desk.runner.store import RunInstance, RunStore


def test_paper_book_isolates_accounts(tmp_path: Path) -> None:
    book = PaperAccountBook(tmp_path)
    guest = book.get("GUEST", "")
    person = book.get("PERSON", "13")
    assert guest is not person

    guest.buy("600000", 1000, 10.0)
    assert guest.positions
    assert person.positions == {}
    assert person.cash > guest.cash

    # GUEST 沿用历史文件名，个人账号独立文件，互不覆盖
    assert book.path_for("GUEST").name == "paper_account.json"
    assert person.storage_path.name == "paper_account_person-13.json"


def test_t_plus_one_auto_unlocks_next_day(tmp_path: Path) -> None:
    acct = PaperTradingAccount(storage_path=tmp_path / "p.json")
    acct.buy("600000", 100, 10.0)
    assert acct.positions["600000"].available_qty == 0  # 当日买入锁定
    acct.settle_day()
    assert acct.positions["600000"].available_qty == 100
    assert acct.sell("600000", 100, 11.0)["ok"] is True


def test_remaining_capital_caps_cumulative_exposure(tmp_path: Path) -> None:
    book = PaperAccountBook(tmp_path)
    guest = book.default
    mgr = RunManager(
        store=RunStore(tmp_path / "runs.db"), strategy_service=None,
        market=None, paper_account=guest, fqgate_trade=None, trader=None,
        registry=None, paper_book=book)

    run = RunInstance(
        id="t1", strategy_id="s1", strategy_name="t", mode="sim", channel="sim",
        symbols=["USHA600000", "USHA600036", "USHA601318"],
        capital=200_000.0, positions={"USHA600000": 10_000})
    guest.buy("USHA600000", 10_000, 15.0)   # 已投入 150,000

    remaining = mgr._remaining_capital(run)
    assert remaining == pytest.approx(50_000.0, rel=1e-6)
    # 单标的预算 66,666.67，但只剩 50,000 → 实际预算取小者，累计不会超本金
    budget = min(mgr._symbol_budget(run), remaining)
    assert budget == pytest.approx(50_000.0, rel=1e-6)


def test_run_uses_owner_scoped_ledger(tmp_path: Path) -> None:
    book = PaperAccountBook(tmp_path)
    mgr = RunManager(
        store=RunStore(tmp_path / "runs.db"), strategy_service=None,
        market=None, paper_account=book.default, fqgate_trade=None, trader=None,
        registry=None, paper_book=book)

    guest_run = RunInstance(id="g", strategy_id="s", strategy_name="g",
                            mode="sim", channel="sim")
    person_run = RunInstance(id="p", strategy_id="s", strategy_name="p",
                             mode="sim", channel="sim",
                             owner_scope="PERSON", owner_id="13")
    assert mgr._paper_for(guest_run) is mgr.paper
    assert mgr._paper_for(person_run) is book.get("PERSON", "13")
    assert mgr._paper_for(person_run) is not mgr.paper


def test_seed_cash_never_zero(tmp_path: Path) -> None:
    """本金投满后策略实例现金不能给 0：backtrader 会除零，实例直接失效。"""
    book = PaperAccountBook(tmp_path)
    guest = book.default
    mgr = RunManager(
        store=RunStore(tmp_path / "runs.db"), strategy_service=None,
        market=None, paper_account=guest, fqgate_trade=None, trader=None,
        registry=None, paper_book=book)

    run = RunInstance(
        id="t2", strategy_id="s1", strategy_name="t", mode="sim", channel="sim",
        symbols=["USHA600000"], capital=200_000.0, positions={"USHA600000": 20_000})
    guest.buy("USHA600000", 20_000, 10.0)   # 已投入 200,000，剩余 0

    assert mgr._remaining_capital(run) == pytest.approx(0.0, abs=1e-6)
    seed_cash, qty, avg = mgr._seed_account(run, "USHA600000")
    assert seed_cash >= 1_000.0
    assert qty == 20_000 and avg == pytest.approx(10.0, rel=1e-6)


def test_shared_ledger_does_not_lend_positions(tmp_path: Path) -> None:
    """GUEST 账本被多个 run 共用时，实例只能看到/卖出自己的份额。"""
    import asyncio
    from types import SimpleNamespace

    book = PaperAccountBook(tmp_path)
    guest = book.default
    mgr = RunManager(
        store=RunStore(tmp_path / "runs.db"), strategy_service=None,
        market=None, paper_account=guest, fqgate_trade=None, trader=None,
        registry=None, paper_book=book)

    guest.buy("USHA600000", 1_000, 10.0)   # 账本里有别的实例买的 1,000 股

    other_run = RunInstance(id="o", strategy_id="s", strategy_name="o",
                            mode="sim", channel="sim",
                            symbols=["USHA600000"], capital=200_000.0)
    # 注入份额只按 run 自己记录：run 没记录 → 看到 0 股
    _, qty, _ = mgr._seed_account(other_run, "USHA600000")
    assert qty == 0
    # 卖出被挡回，不会平掉别人的仓
    res = asyncio.run(mgr._exec_sell(
        other_run, "USHA600000", "USHA", "600000", 10.5,
        SimpleNamespace(qty=None, ratio=None, reason=""), {}))
    assert res["ok"] is False and "未持有" in res["reason"]
    assert guest.positions["USHA600000"].qty == 1_000

    # 成交同步用增量而不是账本全量
    owner_run = RunInstance(id="m", strategy_id="s", strategy_name="m",
                            mode="sim", channel="sim",
                            symbols=["USHA600000"], capital=200_000.0)
    mgr._sync_from_paper(owner_run, "USHA600000", side="buy", qty=300)
    assert owner_run.positions["USHA600000"] == 300


def test_buy_rejects_when_capital_exhausted(tmp_path: Path) -> None:
    """本金投满时买入直接短路，给一句人话原因，不再进风控闸门。"""
    import asyncio
    from types import SimpleNamespace

    book = PaperAccountBook(tmp_path)
    guest = book.default
    mgr = RunManager(
        store=RunStore(tmp_path / "runs.db"), strategy_service=None,
        market=None, paper_account=guest, fqgate_trade=None, trader=None,
        registry=None, paper_book=book)

    run = RunInstance(id="f", strategy_id="s", strategy_name="f", mode="sim",
                      channel="sim", symbols=["USHA600000"],
                      capital=200_000.0, positions={"USHA600000": 20_000})
    guest.buy("USHA600000", 20_000, 10.0)

    res = asyncio.run(mgr._exec_buy(
        run, "USHA600000", "USHA", "600000", 10.0,
        SimpleNamespace(qty=None, ratio=None, reason=""), {}))
    assert res["ok"] is False
    assert "本金已投满" in res["reason"]
    assert "200000.00" in res["reason"]
