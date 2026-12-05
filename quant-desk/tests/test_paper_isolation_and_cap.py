"""模拟盘归属隔离 + 累计建仓上限（2026-11-27 链路体检修复的回归）。"""
import asyncio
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

    remaining = asyncio.run(mgr._remaining_capital(run))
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

    assert asyncio.run(mgr._remaining_capital(run)) == pytest.approx(0.0, abs=1e-6)
    seed_cash, qty, avg = asyncio.run(mgr._seed_account(run, "USHA600000"))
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
    _, qty, _ = asyncio.run(mgr._seed_account(other_run, "USHA600000"))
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
    asyncio.run(mgr._sync_from_paper(owner_run, "USHA600000", side="buy", qty=300))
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


def test_paper_deposit_and_withdraw_keep_cash_conserved(tmp_path: Path) -> None:
    """入金/出金只动本机纸面账本，现金与本金基数同步，且留下资金流水。"""
    acct = PaperTradingAccount(initial_cash=100_000,
                               storage_path=tmp_path / "p.json")
    assert acct.deposit(50_000, "追加本金")["ok"] is True
    assert acct.cash == pytest.approx(150_000)
    assert acct.initial_cash == pytest.approx(150_000)

    assert acct.withdraw(20_000, "取回")["ok"] is True
    assert acct.cash == pytest.approx(130_000)
    assert acct.initial_cash == pytest.approx(130_000)

    assert [f.kind for f in acct.cash_flows] == ["deposit", "withdraw"]
    assert acct.cash_flows[-1].cash_after == pytest.approx(130_000)
    # 重启后流水与余额都还在
    again = PaperTradingAccount(storage_path=tmp_path / "p.json")
    assert again.cash == pytest.approx(130_000)
    assert len(again.cash_flows) == 2


def test_paper_withdraw_rejects_overdraft(tmp_path: Path) -> None:
    """出金只允许动可用现金，不允许把持仓市值当成现金抽走。"""
    acct = PaperTradingAccount(initial_cash=100_000,
                               storage_path=tmp_path / "p.json")
    acct.buy("600000", 1_000, 10.0)   # 现金只剩约 9 万
    cash_before = acct.cash

    result = acct.withdraw(cash_before + 1)
    assert result["ok"] is False and "不足" in result["reason"]
    assert acct.cash == pytest.approx(cash_before)
    # 全额出金可以，但不会出成负数
    assert acct.withdraw(cash_before)["ok"] is True
    assert acct.cash == pytest.approx(0.0)


def test_paper_amount_rejects_invalid_values(tmp_path: Path) -> None:
    acct = PaperTradingAccount(storage_path=tmp_path / "p.json")
    for bad in (0, -1, None, "abc", float("inf"), float("nan")):
        assert acct.deposit(bad)["ok"] is False
        assert acct.withdraw(bad)["ok"] is False
    assert acct.cash == pytest.approx(1_000_000)


def test_paper_reset_clears_ledger_and_restarts_from_new_capital(tmp_path: Path) -> None:
    """重置：清仓清成交、交易日归零，并留一条 reset 流水备查。"""
    acct = PaperTradingAccount(initial_cash=100_000,
                               storage_path=tmp_path / "p.json")
    acct.buy("600000", 1_000, 10.0)
    acct.settle_day()
    acct.deposit(10_000)

    result = acct.reset(200_000, "换资金规模")
    assert result["ok"] is True
    assert acct.cash == pytest.approx(200_000)
    assert acct.initial_cash == pytest.approx(200_000)
    assert acct.positions == {} and acct.trades == []
    assert acct.trading_days == 0
    assert [f.kind for f in acct.cash_flows] == ["reset"]

    again = PaperTradingAccount(storage_path=tmp_path / "p.json")
    assert again.cash == pytest.approx(200_000)
    assert again.positions == {} and again.trading_days == 0

    assert acct.reset(0)["ok"] is False
    assert acct.cash == pytest.approx(200_000)


def test_paper_endpoints_reject_overdraft_and_require_confirm(tmp_path: Path) -> None:
    """API 边界：出金超额 400；重置必须显式 confirm，防误触清账本。"""
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from quant_desk.api.app import create_app

    app = create_app()
    app.state.settings = SimpleNamespace(data_dir=tmp_path)
    # 直接挂账本，不跑 lifespan（避免测试里拉起巡检/受控端）
    app.state.paper_book = PaperAccountBook(tmp_path)
    client = TestClient(app)

    assert client.post("/api/paper-trading/deposit",
                       json={"amount": 50_000}).status_code == 200
    assert client.post("/api/paper-trading/withdraw",
                       json={"amount": 2_000_000}).status_code == 400
    assert client.post("/api/paper-trading/reset",
                       json={"initial_cash": 200_000}).status_code == 400
    resp = client.post("/api/paper-trading/reset",
                       json={"initial_cash": 200_000, "confirm": True})
    assert resp.status_code == 200 and resp.json()["initial_cash"] == 200_000
    summary = client.get("/api/paper-trading/summary").json()
    assert summary["cash"] == pytest.approx(200_000)
    assert summary["cash_flows"][0]["kind"] == "reset"
    # 「立即补结算」只刷新，不再推进天数：连点两次仍是 0 天
    for _ in range(2):
        assert client.post("/api/paper-trading/settle").json()["trading_days"] == 0


def test_paper_order_rejects_nonpositive_qty_and_price(tmp_path: Path) -> None:
    """数量/价格必须为正：负数量曾能绕过资金检查反向加钱、凭空加仓。"""
    acct = PaperTradingAccount(initial_cash=100_000,
                               storage_path=tmp_path / "p.json")
    for bad_qty in (0, -100):
        assert acct.buy("600000", bad_qty, 10.0)["ok"] is False
    for bad_price in (0, -1.0, None, float("inf"), float("nan")):
        assert acct.buy("600000", 100, bad_price)["ok"] is False
    assert acct.cash == pytest.approx(100_000)
    assert acct.positions == {}

    acct.buy("600000", 100, 10.0)
    cash_after_buy = acct.cash
    for bad_qty in (0, -50):
        assert acct.sell("600000", bad_qty, 10.0)["ok"] is False
    for bad_price in (0, -1.0, float("nan")):
        assert acct.sell("600000", 100, bad_price)["ok"] is False
    assert acct.cash == pytest.approx(cash_after_buy)
    assert acct.positions["600000"].qty == 100


def test_paper_ledger_restores_known_fields_and_skips_bad_rows(tmp_path: Path) -> None:
    """账本跨版本增删字段：未知字段忽略、坏行只丢那一行，不整本按空仓重置。"""
    import json

    path = tmp_path / "p.json"
    path.write_text(json.dumps({
        "initial_cash": 100_000, "cash": 90_000,
        "trading_days": 3, "started_at": "2026-11-01T09:30:00",
        "positions": {
            "600000": {"symbol": "600000", "qty": 100, "avg_cost": 10.0,
                       "available_qty": 100, "legacy_note": "旧字段"},
            "REMOVED": "不是字典的行",
        },
        "trades": [
            {"symbol": "600000", "side": "buy", "qty": 100, "price": 10.0,
             "value": 1_000.0, "cost": 5.0, "timestamp": "2026-11-01T09:30:00"},
            {"symbol": "600000", "side": "buy"},
        ],
        "cash_flows": [
            {"timestamp": "2026-11-01T09:30:00", "kind": "deposit",
             "amount": 100_000.0, "cash_after": 100_000.0, "unknown": 1},
            {"kind": "deposit"},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    acct = PaperTradingAccount(storage_path=path)
    assert acct.cash == pytest.approx(90_000)
    assert acct.positions["600000"].qty == 100
    assert "REMOVED" not in acct.positions
    assert len(acct.trades) == 1
    assert len(acct.cash_flows) == 1


def test_paper_corrupt_ledger_is_backed_up_before_reset(tmp_path: Path) -> None:
    """读不懂的账本先留档再按空仓初始化：不能被随后的 _save 悄悄覆盖。"""
    path = tmp_path / "p.json"
    path.write_text('{"cash": 90000, "positions": ', encoding="utf-8")

    acct = PaperTradingAccount(storage_path=path)
    assert acct.cash == pytest.approx(1_000_000)

    backups = list(tmp_path.glob("p.json.broken-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8").startswith('{"cash": 90000')
    # 新账本可以正常落盘（不是把坏文件留着继续踩）
    acct._save()
    assert path.exists()
