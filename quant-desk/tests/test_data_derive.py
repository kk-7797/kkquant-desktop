"""P3a 派生规则：板块/涨跌幅、涨停池、连板、首板、复权因子。"""
from __future__ import annotations

from quant_desk.data.derive import (
    derive_adj_factors,
    derive_limit_pool,
    derive_limit_row,
    derive_profile,
    group_limit_pool_by_date,
)


def _bar(date: str, o: float, h: float, low: float, c: float,
         pre: float | None = None, volume: float = 1000) -> dict:
    row = {"date": date, "open": o, "high": h, "low": low, "close": c,
           "volume": volume}
    if pre is not None:
        row["pre_close"] = pre
    return row


def test_board_rules() -> None:
    assert derive_profile("600519").limit_pct == 0.10
    assert derive_profile("600519").lot_size == 100
    star = derive_profile("688981")
    assert (star.board, star.limit_pct, star.lot_size) == ("star", 0.20, 200)
    assert derive_profile("300750").limit_pct == 0.20
    assert derive_profile("830799").limit_pct == 0.30
    assert derive_profile("920001").board == "bse"
    assert derive_profile("900901").board == "b_share"


def test_st_only_main_board_narrows_to_five_percent() -> None:
    main = derive_profile("600519", is_st=True, as_of="2026-11-30")
    assert main.limit_pct == 0.05
    assert main.limit_pct_source == "st"
    assert main.pit_ok is True
    # 创业板/科创板 ST 仍是 20%，不能一律按 5%
    assert derive_profile("300750", is_st=True).limit_pct == 0.20
    assert derive_profile("688981", is_st=True).limit_pct == 0.20


def test_st_can_be_inferred_from_name_but_not_pit() -> None:
    prof = derive_profile("600519", name="*ST 茅台", as_of="2026-11-30")
    assert prof.is_st is True
    assert prof.limit_pct == 0.05
    assert prof.pit_ok is False
    assert any("point-in-time" in w for w in prof.warnings)


def test_explicit_st_overrides_name_and_sets_pit() -> None:
    prof = derive_profile("600519", name="*ST 茅台", is_st=False,
                          as_of="2026-11-30")
    assert prof.is_st is False
    assert prof.limit_pct == 0.10
    assert prof.pit_ok is True


def test_ipo_windows() -> None:
    assert derive_profile("688981", listed_days=3).limit_pct == 0.0
    assert derive_profile("300750", listed_days=5).limit_pct == 0.0
    assert derive_profile("830799", listed_days=2).limit_pct == 0.0
    assert derive_profile("600519", listed_days=1).limit_pct == 0.44
    assert derive_profile("600519", listed_days=2).limit_pct == 0.10


def test_unknown_board_does_not_guess_limit() -> None:
    prof = derive_profile("ABC")
    assert prof.board == "unknown"
    assert prof.limit_pct is None
    assert prof.lot_size == 0
    row = derive_limit_row(_bar("2026-11-30", 10, 11, 10, 11), prof,
                           prev_close=10)
    assert row is not None
    assert row["limitType"] == "unknown"


def test_limit_price_rounds_half_up_to_cent() -> None:
    prof = derive_profile("600519")
    # 10.01 * 1.1 = 11.011 → 四舍五入 11.01；银行家舍入会得到 11.01 之外的误差
    row = derive_limit_row(_bar("2026-11-30", 11, 11, 10, 11, pre=10.01), prof)
    assert row is not None
    assert row["limitUp"] == 11.01


def test_limit_up_one_word() -> None:
    prof = derive_profile("600519")
    row = derive_limit_row(_bar("2026-11-30", 11, 11, 11, 11, pre=10), prof,
                           has_prior_bar=True)
    assert row is not None
    assert row["limitType"] == "up"
    assert row["sealType"] == "one_word"
    assert row["streak"] == 1
    assert row["firstBoard"] is True


def test_limit_up_t_shape_and_ambiguous_seal() -> None:
    prof = derive_profile("600519")
    t = derive_limit_row(_bar("2026-11-30", 11, 11, 10.5, 11, pre=10), prof)
    assert t is not None and t["sealType"] == "t_shape"
    ambiguous = derive_limit_row(_bar("2026-12-01", 10.5, 11, 10.2, 11, pre=10),
                                 prof)
    assert ambiguous is not None
    assert ambiguous["sealType"] == "normal"
    assert ambiguous["warnings"]


def test_limit_down_and_broken_boards() -> None:
    prof = derive_profile("600519")
    down = derive_limit_row(_bar("2026-11-30", 9, 9.2, 9, 9, pre=10), prof)
    assert down is not None and down["limitType"] == "down"
    broken = derive_limit_row(_bar("2026-11-30", 10, 11, 10, 10.5, pre=10), prof)
    assert broken is not None
    assert broken["limitType"] == "broken_up"
    assert broken["broken"] is True
    assert broken["streak"] == 0


def test_streak_and_first_board() -> None:
    bars = [
        _bar("2026-11-27", 10, 10.2, 9.9, 10, pre=10),
        _bar("2026-11-28", 10, 11, 10, 11, pre=10),
        _bar("2026-11-29", 11, 12.1, 11, 12.1, pre=11),
        _bar("2026-11-30", 12.1, 13.31, 12.1, 13.31, pre=12.1),
    ]
    rows = derive_limit_pool({"600519": bars})
    assert [r["streak"] for r in rows] == [0, 1, 2, 3]
    assert [r["firstBoard"] for r in rows] == [False, True, False, False]


def test_first_bar_limit_up_is_ambiguous() -> None:
    rows = derive_limit_pool({"600519": [
        _bar("2026-11-30", 11, 11, 11, 11, pre=10)]})
    assert rows[0]["streak"] == 1
    assert rows[0]["firstBoard"] is None


def test_streak_resets_after_broken_board() -> None:
    bars = [
        _bar("2026-11-27", 10, 11, 10, 11, pre=10),
        _bar("2026-11-28", 11, 12.1, 10.8, 11.5, pre=11),
        _bar("2026-11-30", 11.5, 12.65, 11.5, 12.65, pre=11.5),
    ]
    rows = derive_limit_pool({"600519": bars})
    assert [r["limitType"] for r in rows] == ["up", "broken_up", "up"]
    assert [r["streak"] for r in rows] == [1, 0, 1]
    assert [r["firstBoard"] for r in rows] == [None, False, True]


def test_suspended_and_missing_prev_close() -> None:
    prof = derive_profile("600519")
    suspended = derive_limit_row(
        _bar("2026-11-30", 10, 10, 10, 10, pre=10, volume=0), prof)
    assert suspended is not None and suspended["limitType"] == "suspended"
    unknown = derive_limit_row(_bar("2026-11-30", 10, 11, 10, 11), prof)
    assert unknown is not None and unknown["limitType"] == "unknown"


def test_st_limit_price_uses_five_percent() -> None:
    prof = derive_profile("600519", is_st=True, as_of="2026-11-30")
    row = derive_limit_row(_bar("2026-11-30", 10.5, 10.5, 10.5, 10.5, pre=10),
                           prof)
    assert row is not None
    assert row["limitUp"] == 10.50
    assert row["limitType"] == "up"


def test_chinext_and_bse_limits() -> None:
    cy = derive_limit_row(_bar("2026-11-30", 12, 12, 12, 12, pre=10),
                          derive_profile("300750"))
    assert cy is not None and cy["limitUp"] == 12.0 and cy["limitType"] == "up"
    bse = derive_limit_row(_bar("2026-11-30", 13, 13, 13, 13, pre=10),
                           derive_profile("830799"))
    assert bse is not None and bse["limitUp"] == 13.0 and bse["limitType"] == "up"


def test_pool_groups_and_sorts() -> None:
    rows = derive_limit_pool({
        "600519": [_bar("2026-11-30", 11, 11, 11, 11, pre=10)],
        "300750": [_bar("2026-11-30", 10.0, 10.2, 9.9, 10.1, pre=10)],
    })
    assert [r["symbol"] for r in rows] == ["USHA600519", "USZA300750"]
    grouped = group_limit_pool_by_date(rows)
    assert len(grouped["2026-11-30"]) == 2


def test_adj_factor_cash_and_split() -> None:
    rows = derive_adj_factors([
        {"date": "2026-06-01", "pre_close": 10, "cash_div": 0.5,
         "split_ratio": 1.0},
        {"date": "2026-09-01", "pre_close": 9, "cash_div": 0,
         "split_ratio": 0},
    ])
    assert rows[0]["valid"] is True
    assert rows[0]["factor"] == 0.475
    assert rows[0]["cumulative"] == 0.475
    assert rows[1]["factor"] == 1.0
    assert rows[1]["cumulative"] == 0.475


def test_adj_factor_invalid_rows_do_not_break_series() -> None:
    rows = derive_adj_factors([
        {"date": "2026-06-01", "cash_div": 0.5, "split_ratio": 1},
        {"date": "2026-07-01", "pre_close": 10, "cash_div": 0,
         "split_ratio": -1},
        {"date": "2026-08-01", "pre_close": 10, "cash_div": 1,
         "split_ratio": 0},
    ])
    assert [r["valid"] for r in rows] == [False, False, True]
    assert rows[2]["cumulative"] == 0.9
    assert all(r["warnings"] for r in rows[:2])


def test_profile_to_dict_shape() -> None:
    item = derive_profile("600519").to_dict()
    assert item["symbol"] == "USHA600519"
    assert item["boardLabel"] == "沪市主板"
    assert item["ruleVersion"] == "cn-limit-1"
