"""T22：游客数据 → PERSON 的显式导入。

守四条口径：
1. 不确认不导入（``confirm`` 缺省 False）；
2. 导入是复制，GUEST 行一条不少，PERSON 行一条不覆盖；
3. 同一账号只导一次，第二次返回 already_adopted 且不产生重复行；
4. 外键跟着改指：回测/版本/信号指向新策略 id，结算指向新建议 id。
"""
import sqlite3
from datetime import datetime

import pytest

from quant_desk.local.adopt import AdoptError, adopt_guest_data, preview_guest_data
from quant_desk.local.migration import run_migration
from quant_desk.strategy.store import StrategyStore
from quant_desk.memory.store import MemoryStore
from quant_desk.advice.store import AdviceStore


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "quant_desk.sqlite3"
    run_migration(path)
    for store in (StrategyStore(path), MemoryStore(path), AdviceStore(path)):
        store.close()
    return path


def _seed_guest(db):
    """造一份游客数据：1 策略 + 1 版本 + 1 回测 + 1 记忆 + 1 建议 + 1 结算 + 1 信号。"""
    conn = sqlite3.connect(str(db))
    now = _now()
    conn.execute(
        "INSERT INTO strategy (id, name, description, code, params_json, status, version,"
        " explanation, tags_json, source, created_at, updated_at, owner_scope, owner_id)"
        " VALUES ('s-guest','游客策略','desc','code','{}','draft',1,NULL,NULL,'octop',?,?,"
        " 'GUEST','')", (now, now),
    )
    conn.execute(
        "INSERT INTO strategy_version (strategy_id, version, code, params_json, created_at)"
        " VALUES ('s-guest',1,'code','{}',?)", (now,),
    )
    conn.execute(
        "INSERT INTO strategy_backtest (id, strategy_id, market, code, count, result_json,"
        " created_at, owner_scope) VALUES ('bt-guest','s-guest','USHA','600519',250,'{}',?,"
        " 'GUEST')", (now,),
    )
    conn.execute(
        "INSERT INTO memory (id, category, key, value, source, source_type, created_at,"
        " updated_at, expired, owner_scope) VALUES ('m-guest','pref','k','v','user','explicit',"
        "?,?,0,'GUEST')", (now, now),
    )
    conn.execute(
        "INSERT INTO advice (id, created_at, trade_date, symbol, market, side, qty, price_ref,"
        " stop_loss, position_pct, thesis, confidence, evidence_json, status, decided_at,"
        " reject_reason, order_client_id, source, owner_scope)"
        " VALUES ('a-guest',?,'2026-11-10','600519','USHA','buy',100,1700,1600,0.2,'t','high',"
        " '[]','proposed',NULL,NULL,'ord-guest','scan','GUEST')", (now,),
    )
    conn.execute(
        "INSERT INTO advice_outcome (advice_id, settle_date, horizon_days, price_at_settle,"
        " pnl_pct, hit_stop, outcome) VALUES ('a-guest','2026-11-11',1,1750.0,2.9,0,'win')",
    )
    conn.execute(
        "INSERT INTO strategy_signal (id, strategy_id, advice_id, symbol, market, side, qty,"
        " price_ref, stop_loss, reason, conflict_status, conflict_with, is_paper, created_at,"
        " owner_scope) VALUES ('sig-guest','s-guest','a-guest','600519','USHA','buy',100,1700,"
        "1600,'r','pending',NULL,0,?, 'GUEST')", (now,),
    )
    conn.commit()
    conn.close()


def _counts(db):
    conn = sqlite3.connect(str(db))
    try:
        out = {}
        for table in ("strategy", "strategy_backtest", "memory", "advice",
                      "advice_outcome", "strategy_signal", "strategy_version"):
            for scope in ("GUEST", "PERSON"):
                if table in ("advice_outcome", "strategy_version"):
                    if scope != "PERSON":
                        continue
                    if table == "advice_outcome":
                        out["outcome"] = conn.execute(
                            "SELECT count(*) FROM advice_outcome").fetchone()[0]
                    else:
                        out["versions"] = conn.execute(
                            "SELECT count(*) FROM strategy_version").fetchone()[0]
                    continue
                if table == "strategy":
                    out[f"strategy_{scope}"] = conn.execute(
                        f"SELECT count(*) FROM strategy WHERE owner_scope='{scope}'").fetchone()[0]
                else:
                    out[f"{table}_{scope}"] = conn.execute(
                        f"SELECT count(*) FROM {table} WHERE owner_scope='{scope}'").fetchone()[0]
        return out
    finally:
        conn.close()


def test_preview_counts_without_writing(db):
    _seed_guest(db)
    before = _counts(db)
    preview = preview_guest_data(db, "u-1")
    assert preview["strategies"] == 1
    assert preview["backtests"] == 1
    assert preview["memories"] == 1
    assert preview["advices"] == 1
    assert preview["signals"] == 1
    assert preview["total"] == 5
    assert preview["already_adopted"] is False
    assert _counts(db) == before, "预览不能写库"


def test_requires_explicit_confirm(db):
    _seed_guest(db)
    with pytest.raises(AdoptError):
        adopt_guest_data(db, "u-1", confirm=False)
    with pytest.raises(AdoptError):
        adopt_guest_data(db, "", confirm=True)
    assert _counts(db)["strategy_PERSON"] == 0


def test_adopt_copies_and_keeps_guest(db):
    _seed_guest(db)
    result = adopt_guest_data(db, "u-1", confirm=True)
    assert result["ok"] and not result["already_adopted"]
    assert result["copied"]["strategies"] == 1

    c = _counts(db)
    assert c["strategy_GUEST"] == 1, "游客数据退出登录后必须还在"
    assert c["strategy_PERSON"] == 1
    assert c["memory_GUEST"] == c["memory_PERSON"] == 1
    assert c["advice_GUEST"] == c["advice_PERSON"] == 1
    assert c["strategy_signal_GUEST"] == c["strategy_signal_PERSON"] == 1
    assert c["outcome"] == 2, "结算行随建议一起复制"
    assert c["versions"] == 2

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    new_strategy = conn.execute(
        "SELECT * FROM strategy WHERE owner_scope='PERSON'").fetchone()
    new_advice = conn.execute("SELECT * FROM advice WHERE owner_scope='PERSON'").fetchone()
    new_bt = conn.execute("SELECT * FROM strategy_backtest WHERE owner_scope='PERSON'").fetchone()
    new_sig = conn.execute("SELECT * FROM strategy_signal WHERE owner_scope='PERSON'").fetchone()
    new_outcome = conn.execute(
        "SELECT * FROM advice_outcome WHERE advice_id != 'a-guest'").fetchone()
    conn.close()

    assert new_strategy["id"] != "s-guest"
    assert new_strategy["owner_id"] == "u-1"
    assert new_bt["strategy_id"] == new_strategy["id"], "回测必须指向新策略"
    assert new_sig["strategy_id"] == new_strategy["id"]
    assert new_sig["advice_id"] == new_advice["id"], "信号必须指向新建议"
    assert new_outcome["advice_id"] == new_advice["id"]
    assert new_advice["order_client_id"] is None, "外部委托号不能复制（会撞号）"


def test_second_adopt_is_noop(db):
    _seed_guest(db)
    adopt_guest_data(db, "u-1", confirm=True)
    first = _counts(db)
    again = adopt_guest_data(db, "u-1", confirm=True)
    assert again["already_adopted"] is True
    assert _counts(db) == first, "重复导入不能产生重复行"


def test_person_rows_are_not_overwritten(db):
    _seed_guest(db)
    conn = sqlite3.connect(str(db))
    now = _now()
    conn.execute(
        "INSERT INTO strategy (id, name, description, code, params_json, status, version,"
        " explanation, tags_json, source, created_at, updated_at, owner_scope, owner_id)"
        " VALUES ('s-person','登录后新建','x','code','{}','draft',1,NULL,NULL,'user',?,?,"
        " 'PERSON','u-1')", (now, now),
    )
    conn.commit()
    conn.close()

    adopt_guest_data(db, "u-1", confirm=True)

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, name FROM strategy WHERE owner_scope='PERSON'").fetchall()
    conn.close()
    names = {r["id"]: r["name"] for r in rows}
    assert names["s-person"] == "登录后新建", "原有登录态数据不能被覆盖"
    assert len(rows) == 2


def test_another_account_gets_its_own_copy(db):
    _seed_guest(db)
    adopt_guest_data(db, "u-1", confirm=True)
    adopt_guest_data(db, "u-2", confirm=True)
    conn = sqlite3.connect(str(db))
    owners = {r[0] for r in conn.execute(
        "SELECT owner_id FROM strategy WHERE owner_scope='PERSON'").fetchall()}
    conn.close()
    assert owners == {"u-1", "u-2"}


def test_empty_guest_marks_adopted_without_rows(db):
    result = adopt_guest_data(db, "u-1", confirm=True)
    assert result.get("empty") is True
    assert preview_guest_data(db, "u-1")["already_adopted"] is True


# --- P6：预览冲突提示 / 单事务回滚 / 审计留痕 --------------------------------

def test_preview_reports_overlap_with_person_space(db):
    """复制一律新建 id，但同名策略/同日同股建议会在界面上出现两份——预览要先说清楚。"""
    _seed_guest(db)
    conn = sqlite3.connect(str(db))
    now = _now()
    conn.execute(
        "INSERT INTO strategy (id, name, description, code, params_json, status, version,"
        " explanation, tags_json, source, created_at, updated_at, owner_scope, owner_id)"
        " VALUES ('s-person','游客策略','x','code','{}','draft',1,NULL,NULL,'user',?,?,"
        " 'PERSON','u-1')", (now, now),
    )
    conn.execute(
        "INSERT INTO advice (id, created_at, trade_date, symbol, market, side, qty, price_ref,"
        " stop_loss, position_pct, thesis, confidence, evidence_json, status, decided_at,"
        " reject_reason, order_client_id, source, owner_scope)"
        " VALUES ('a-person',?,'2026-11-10','600519','USHA','buy',100,1700,1600,0.2,'t','high',"
        " '[]','proposed',NULL,NULL,NULL,'scan','PERSON')", (now,),
    )
    conn.commit()
    conn.close()

    preview = preview_guest_data(db, "u-1")
    assert preview["conflicts"] == {"strategies": 1, "advices": 1}
    assert len(preview["warnings"]) == 2
    assert "同名" in preview["warnings"][0]


def test_adopt_rolls_back_whole_copy_on_failure(db, monkeypatch):
    """中途失败必须整体回滚：不能留下"导了一半"的个人空间。"""
    _seed_guest(db)
    before = _counts(db)

    import quant_desk.local.adopt as adopt_mod

    def boom(conn, advice_map):
        raise RuntimeError("模拟复制失败")

    monkeypatch.setattr(adopt_mod, "_copy_outcomes", boom)
    with pytest.raises(RuntimeError):
        adopt_guest_data(db, "u-1", confirm=True)

    after = _counts(db)
    assert after["strategy_PERSON"] == 0 and after["memory_PERSON"] == 0
    assert after["advice_PERSON"] == 0
    # 已复制的子行也要回滚（strategy_version 没有归属列，直接数行）
    conn = sqlite3.connect(str(db))
    versions = conn.execute("SELECT count(*) FROM strategy_version").fetchone()[0]
    conn.close()
    assert versions == 1, "只剩游客原本那一条版本记录"
    # 没写成脏凭据：修好问题后还能再导一次
    assert preview_guest_data(db, "u-1")["already_adopted"] is False
    # 失败也留痕
    conn = sqlite3.connect(str(db))
    actions = [r[0] for r in conn.execute(
        "SELECT action FROM local_audit ORDER BY created_at").fetchall()]
    conn.close()
    assert "adopt_failed" in actions


def test_adopt_writes_audit_on_success(db):
    _seed_guest(db)
    adopt_guest_data(db, "u-1", confirm=True)
    conn = sqlite3.connect(str(db))
    rows = conn.execute(
        "SELECT actor, action, target FROM local_audit WHERE action='adopt'").fetchall()
    conn.close()
    assert rows and rows[0][0] == "PERSON:u-1"
    assert "strategies=1" in rows[0][2]


def test_memory_already_in_person_space_is_not_copied_again(db):
    """2026-11-28 深度测试：同一条记忆在 PERSON 里已有一份时不要再追加。

    memory 表没有 owner_id，PERSON 空间全局一份；GUEST 行按口径必须保留。
    两边叠加 ⇒ 界面按 all_owners=true 取数时同一条显示两行（实测 4 条实为 2 条）。
    """
    _seed_guest(db)
    conn = sqlite3.connect(str(db))
    row = conn.execute(
        "SELECT category, key, value, source, source_type, created_at, updated_at"
        " FROM memory WHERE owner_scope='GUEST'").fetchone()
    conn.execute(
        "INSERT INTO memory (id, category, key, value, source, source_type, created_at,"
        " updated_at, expired, owner_scope) VALUES ('m-person',?,?,?,?,?,?,?,0,'PERSON')",
        row,
    )
    conn.commit()
    conn.close()

    result = adopt_guest_data(db, "u-1", confirm=True)
    assert result["copied"]["memories"] == 0
    assert result["copied"]["memories_skipped"] == 1

    c = _counts(db)
    assert c["memory_GUEST"] == 1, "游客行依旧保留"
    assert c["memory_PERSON"] == 1, "个人空间不因导入凭空多一份"
