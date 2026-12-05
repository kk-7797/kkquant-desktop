"""盘后复盘卡与周报（W3-3）。

锁两条产品规则：
1. 读不到结算时必须是 ``partial`` + 逐条 errors，不能返回一张"看起来正常"的空卡；
2. 「说过」与「做过」分开算：建议数不等于委托数，混在一起就是自我表扬。
"""
from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from quant_desk.advice.review import build_daily_review, build_weekly_review
from quant_desk.api.app import create_app

from quant_desk.api.routers import advice as advice_router


class _EmptyAdvice:
    """只回答"今天没有建议"的假服务：复盘路由不该因为读不到数据就 500。"""

    async def list(self, **_kw):
        return []

    async def outcomes_for(self, _ids):
        return {}


def test_review_routes_respond_with_empty_advice() -> None:
    """2026-12-05 回归：路由块被误缩进进 class，两处 NameError 让复盘卡与周报直接 500。"""
    app = create_app()
    app.state.advice = _EmptyAdvice()
    client = TestClient(app)
    daily = client.get("/api/review/daily")
    weekly = client.get("/api/review/week")
    assert daily.status_code == 200
    assert daily.json()["counts"]["total"] == 0
    assert weekly.status_code == 200
    assert weekly.json()["said"]["total"] == 0


def test_advice_router_helpers_live_at_module_level() -> None:
    """路由与 _review_data 必须是模块级函数，而不是某个 class 的类属性。"""
    assert callable(advice_router._review_data)  # type: ignore[attr-defined]
    assert callable(advice_router.review_daily)  # type: ignore[attr-defined]
    assert callable(advice_router.review_week)  # type: ignore[attr-defined]



def _advice(**kw) -> SimpleNamespace:
    base = dict(id="a1", symbol="600000", side="buy", qty=100,
                status="proposed", reject_reason=None, order_client_id=None,
                created_at="2026-11-10T09:31:00", trade_date="2026-11-10")
    base.update(kw)
    return SimpleNamespace(**base)


def _outcome(pnl: float, result: str) -> SimpleNamespace:
    return SimpleNamespace(pnl_pct=pnl, outcome=result)


def test_daily_empty_day_says_so_instead_of_blank_card():
    review = build_daily_review(date="2026-11-10", advices=[], outcomes={},
                                generated_at="2026-11-10T15:10:00")
    assert review["status"] == "ok"
    assert review["counts"]["total"] == 0
    assert "当日没有产生建议" in review["notes"][0]
    # 空卡必须有解释，不能只有 0
    assert "空不代表没问题" in review["notes"][0]


def test_daily_counts_and_headline():
    advices = [
        _advice(id="a1", status="accepted"),
        _advice(id="a2", status="rejected", reject_reason="too_expensive"),
        _advice(id="a3", status="proposed"),
        _advice(id="a4", status="expired"),
    ]
    review = build_daily_review(date="2026-11-10", advices=advices, outcomes={},
                                generated_at="2026-11-10T15:10:00")
    assert review["counts"] == {
        "proposed": 1, "accepted": 1, "rejected": 1, "executed": 0,
        "expired": 1, "total": 4,
    }
    assert "确认 1" in review["headline"] and "拒绝 1" in review["headline"]
    assert "尚无结算样本" in review["notes"][0]


def test_daily_settled_rows_carry_outcome():
    advices = [_advice(id="a1", status="executed", order_client_id="gl-1")]
    review = build_daily_review(
        date="2026-11-10", advices=advices,
        outcomes={"a1": _outcome(3.5, "win")},
        generated_at="2026-11-10T15:10:00")
    assert review["settled"] == 1
    assert review["rows"][0]["pnl_pct"] == 3.5
    assert review["rows"][0]["outcome"] == "win"
    assert review["rows"][0]["ordered"] is True


def test_daily_outcome_read_failure_is_partial_not_silent():
    review = build_daily_review(
        date="2026-11-10", advices=[_advice(status="accepted")], outcomes=None,
        generated_at="2026-11-10T15:10:00")
    assert review["status"] == "partial"
    assert any("结算结果读取失败" in e for e in review["errors"])


def test_weekly_separates_said_from_did():
    advices = [
        _advice(id="a1", status="executed", order_client_id="gl-1"),
        _advice(id="a2", status="accepted"),
        _advice(id="a3", status="rejected", reject_reason="qty_adjusted"),
        _advice(id="a4", status="rejected", reject_reason="too_expensive"),
        _advice(id="a5", status="proposed"),
    ]
    review = build_weekly_review(
        date_from="2026-11-09", date_to="2026-11-15", advices=advices,
        outcomes={"a1": _outcome(4.0, "win")},
        generated_at="2026-11-15T15:10:00")

    assert review["said"]["total"] == 5
    assert review["did"]["ordered"] == 1
    assert review["did"]["accepted_not_ordered"] == 1
    gaps = {g["key"]: g["count"] for g in review["gaps"]}
    assert gaps["accepted_not_ordered"] == 1
    assert gaps["qty_adjusted"] == 1
    assert review["rejects"] == {"qty_adjusted": 1, "too_expensive": 1}
    assert review["win_rate"] == 100.0
    assert review["avg_pnl_pct"] == 4.0
    assert "本周说过 5 条" in review["headline"]
    assert "真下单 1 条" in review["headline"]


def test_weekly_no_settled_samples_gives_no_win_rate():
    review = build_weekly_review(
        date_from="2026-11-09", date_to="2026-11-15",
        advices=[_advice(status="accepted")], outcomes={},
        generated_at="2026-11-15T15:10:00")
    assert review["win_rate"] is None
    assert review["avg_pnl_pct"] is None
    assert "尚无结算样本" in review["notes"][0]


def test_weekly_outcome_failure_marks_partial_and_no_win_rate():
    review = build_weekly_review(
        date_from="2026-11-09", date_to="2026-11-15",
        advices=[_advice(status="executed", order_client_id="gl-1")],
        outcomes=None, generated_at="2026-11-15T15:10:00")
    assert review["status"] == "partial"
    assert review["win_rate"] is None
    assert any("结算结果读取失败" in e for e in review["errors"])
