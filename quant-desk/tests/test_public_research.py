"""公共研究源：解析口径、信封、落库与探测（不跑网络）。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.clients.public_research import (
    PublicResearchClient,
    ResearchFetch,
    board_numeric,
    classify_error,
    code_of,
    parse_announcements,
    parse_estimates,
    parse_financials,
    parse_pe_history,
    parse_sector_directory,
    parse_sector_members,
)
from quant_desk.data.probe import probe_public_research
from quant_desk.data.store import DataStore

# 以下 fixture 的形状取自 2026-12-14 对 600519 的实抓结果（删掉了无关字段）
FINANCIALS = {
    "success": True,
    "result": {"data": [
        {"REPORTDATE": "2026-09-30 00:00:00",
         "TOTAL_OPERATE_INCOME": 133283652508.95,
         "PARENT_NETPROFIT": 64467425981.95, "WEIGHTAVG_ROE": 24.47,
         "YSTZ": 1.8179, "SJLTZ": -0.25, "BASIC_EPS": 51.53, "BPS": 216.95,
         "NOTICE_DATE": "2026-10-31 00:00:00", "DATATYPE": "2026年 三季报"},
        {"REPORTDATE": "2026-06-30 00:00:00",
         "TOTAL_OPERATE_INCOME": 91000000000.0,
         "PARENT_NETPROFIT": 45000000000.0, "WEIGHTAVG_ROE": 17.1,
         "YSTZ": 9.1, "SJLTZ": 15.5, "BASIC_EPS": 36.0, "BPS": 205.0,
         "NOTICE_DATE": "2026-08-15 00:00:00", "DATATYPE": "2026年 半年报"},
    ]},
}

ESTIMATES = {
    "success": True,
    "result": {"data": [{
        "SECURITY_NAME_ABBR": "贵州茅台", "INDUSTRY_BOARD": "白酒Ⅱ",
        "RATING_ORG_NUM": 43, "RATING_BUY_NUM": 34, "RATING_ADD_NUM": 9,
        "RATING_NEUTRAL_NUM": None, "RATING_REDUCE_NUM": None,
        "YEAR1": 2025, "YEAR_MARK1": "A", "EPS1": 65.85,
        "YEAR2": 2026, "YEAR_MARK2": "E", "EPS2": 66.9,
        "YEAR3": 2027, "YEAR_MARK3": "E", "EPS3": 70.82,
        "DEC_AIMPRICEMAX": 1785.75, "DEC_AIMPRICEMIN": 1556,
    }]},
}

VALUATION = {
    "success": True,
    "result": {"data": [
        {"TRADE_DATE": "2026-12-14 00:00:00", "PE_TTM": 23.43,
         "PE_LAR": 23.38, "PB_MRQ": 7.0975, "PS_TTM": 11.03,
         "CLOSE_PRICE": 1539.8, "TOTAL_MARKET_CAP": 1924875649219.8},
        {"TRADE_DATE": "2026-12-11 00:00:00", "PE_TTM": 23.5,
         "PE_LAR": 23.4, "PB_MRQ": 7.1, "PS_TTM": 11.0,
         "CLOSE_PRICE": 1541.0, "TOTAL_MARKET_CAP": 1926000000000.0},
    ]},
}

ANNOUNCEMENTS = {
    "data": {"list": [
        {"art_code": "AN202612111832628858",
         "codes": [{"stock_code": "600519"}],
         "columns": [{"column_name": "分配方案实施"}],
         "notice_date": "2026-12-12 00:00:00",
         "title": "贵州茅台:2026年中期权益分派实施公告"},
        {"art_code": "AN202611271832113732",
         "codes": [{"stock_code": "600519"}],
         "columns": [{"column_name": "股东大会"}],
         "notice_date": "2026-11-28 00:00:00",
         "title": "贵州茅台:2026年第二次临时股东大会决议公告"},
    ]},
}


# --- 代码归一与异常分类 --------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("600519", "600519"),
    ("USHA600519", "600519"),
    ("600519.SH", "600519"),
    ("  000001 ", "000001"),
    ("ABC", ""),
])
def test_code_of(raw, expected) -> None:
    assert code_of(raw) == expected


def test_classify_error_keeps_probe_keywords() -> None:
    assert classify_error(TimeoutError("x"))[0] == "timeout"
    assert "超时" in classify_error(TimeoutError("x"))[1]
    assert classify_error(RuntimeError("HTTP 401 Unauthorized"))[0] == "auth"
    assert classify_error(RuntimeError("HTTP 404"))[0] == "unsupported"
    assert classify_error(ValueError("缺少 result"))[0] == "bad_response"
    assert classify_error(RuntimeError("All connection attempts failed"))[0] == "absent"


# --- 解析 ---------------------------------------------------------------------

def test_parse_financials_sorts_desc_and_keeps_core_fields() -> None:
    rows, missing = parse_financials(FINANCIALS)
    assert [r["reportPeriod"] for r in rows] == ["2026-09-30", "2026-06-30"]
    assert rows[0]["revenue"] == pytest.approx(133283652508.95)
    assert rows[0]["revenueYoY"] == pytest.approx(1.8179)
    assert rows[0]["publishedAt"] == "2026-10-31"
    # debt_ratio 公共源不提供，但不因此整批降级成 partial
    assert missing == []


def test_parse_estimates_expands_years_and_flags_estimates() -> None:
    rows, missing = parse_estimates(ESTIMATES)
    assert missing == []
    item = rows[0]
    assert item["ratings"]["orgs"] == 43
    assert [e["year"] for e in item["epsForecast"]] == [2025, 2026, 2027]
    assert [e["isEstimate"] for e in item["epsForecast"]] == [False, True, True]
    assert item["targetPrice"] == {"min": 1556, "max": 1785.75}


def test_parse_estimates_marks_missing_blocks() -> None:
    payload = {"success": True, "result": {"data": [{"YEAR1": 2026}]}}
    rows, missing = parse_estimates(payload)
    assert rows and missing == ["eps_forecast", "target_price"]


def test_parse_pe_history_sorts_desc() -> None:
    rows, missing = parse_pe_history(VALUATION)
    assert [r["asOf"] for r in rows] == ["2026-12-14", "2026-12-11"]
    assert rows[0]["peTtm"] == pytest.approx(23.43)
    assert missing == []


def test_parse_announcements_builds_detail_url() -> None:
    rows, missing = parse_announcements(ANNOUNCEMENTS)
    assert missing == []
    assert rows[0]["title"].startswith("贵州茅台")
    assert rows[0]["type"] == "分配方案实施"
    assert rows[0]["url"].endswith(
        "/600519/AN202612111832628858.html")


def test_parse_rejects_unknown_report_instead_of_guessing() -> None:
    with pytest.raises(ValueError):
        parse_financials({"success": False, "message": "报表配置不存在"})
    with pytest.raises(ValueError):
        parse_financials({"success": True, "result": None})


# --- 客户端信封 ---------------------------------------------------------------

class Recorder:
    def __init__(self, payload=None, exc: Exception | None = None) -> None:
        self.payload = payload
        self.exc = exc
        self.calls: list[tuple[str, dict]] = []

    async def __call__(self, url: str, params: dict):
        self.calls.append((url, params))
        if self.exc is not None:
            raise self.exc
        return self.payload


@pytest.mark.asyncio
async def test_client_ok_envelope_and_params() -> None:
    recorder = Recorder(FINANCIALS)
    client = PublicResearchClient(recorder, enabled=True)
    fetch = await client.fetch("fundamental.report", "USHA600519", limit=5)
    assert fetch.status == "ok"
    assert fetch.symbol == "600519"
    assert fetch.errors == []
    url, params = recorder.calls[0]
    assert "datacenter" in url
    assert params["reportName"] == "RPT_LICO_FN_CPD"
    assert 'SECURITY_CODE="600519"' in params["filter"]


@pytest.mark.asyncio
async def test_client_announcement_uses_notice_api() -> None:
    recorder = Recorder(ANNOUNCEMENTS)
    client = PublicResearchClient(recorder, enabled=True)
    fetch = await client.fetch("news.announcement", "600519", limit=5)
    assert fetch.status == "ok"
    url, params = recorder.calls[0]
    assert "np-anotice" in url
    assert params["stock_list"] == "600519"


@pytest.mark.asyncio
async def test_client_partial_when_block_missing() -> None:
    payload = {"success": True, "result": {"data": [{"YEAR1": 2026}]}}
    fetch = await PublicResearchClient(Recorder(payload), enabled=True).fetch(
        "estimate.consensus", "600519")
    assert fetch.status == "partial"
    assert fetch.missing == ["eps_forecast", "target_price"]


@pytest.mark.asyncio
async def test_client_failed_paths_do_not_raise() -> None:
    timeout = await PublicResearchClient(
        Recorder(exc=TimeoutError("slow")), enabled=True).fetch("valuation.history", "600519")
    assert timeout.status == "failed"
    assert timeout.errors[0]["class"] == "timeout"

    empty = await PublicResearchClient(
        Recorder({"success": True, "result": {"data": []}}), enabled=True).fetch(
            "valuation.history", "600519")
    assert empty.status == "failed"
    assert empty.errors[0]["class"] == "empty"

    broken = await PublicResearchClient(
        Recorder({"success": False, "message": "报表配置不存在"}), enabled=True).fetch(
            "fundamental.report", "600519")
    assert broken.status == "failed"
    assert broken.errors[0]["class"] == "bad_response"


@pytest.mark.asyncio
async def test_client_is_inert_until_enabled() -> None:
    """仓库零出网守卫的补偿：没有开关就必须一个请求都不发。"""
    recorder = Recorder(FINANCIALS)
    fetch = await PublicResearchClient(recorder).fetch(
        "fundamental.report", "600519")
    assert fetch.status == "failed"
    assert fetch.errors[0]["class"] == "disabled"
    assert recorder.calls == []


@pytest.mark.asyncio
async def test_client_rejects_bad_symbol_without_network() -> None:
    recorder = Recorder(FINANCIALS)
    fetch = await PublicResearchClient(recorder, enabled=True).fetch(
        "fundamental.report", "ABC")
    assert fetch.status == "failed"
    assert fetch.errors[0]["class"] == "bad_request"
    assert recorder.calls == []


# --- 落库 ---------------------------------------------------------------------

def test_research_store_is_idempotent_and_summarised(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        rows, _ = parse_financials(FINANCIALS)
        assert store.upsert_research("fundamental.report", "600519", rows,
                                     source="eastmoney_public") == 2
        # 重抓同两期：覆盖不新增
        assert store.upsert_research("fundamental.report", "600519", rows,
                                     source="eastmoney_public") == 2
        cached = store.research_rows("fundamental.report", symbol="USHA600519")
        assert len(cached) == 2
        assert cached[0]["asOf"] == "2026-09-30"
        assert cached[0]["payload"]["netProfit"] == pytest.approx(64467425981.95)

        summary = store.research_summary("fundamental.report")
        assert summary["rows"] == 2
        assert summary["capabilities"]["fundamental.report"]["symbols"] == 1

        # 缺 asOf 的行不允许写入（不猜时点）
        assert store.upsert_research("valuation.history", "600519",
                                     [{"peTtm": 1.0}], source="x") == 0
    finally:
        store.close()


# --- 板块（P1） -----------------------------------------------------------------
# fixture 形状取自 2026-12-14 实抓：RPT_INDUSTRY_LIST 与
# RPT_F10_CORETHEME_BOARDTYPE&filter=(BOARD_CODE="896")

SECTOR_DIRECTORY = {"success": True, "result": {"data": [
    # 实测形态：目录报表的 BOARD_CODE 带前缀（"BK0736"）
    {"BOARD_CODE": "BK0475", "BOARD_NAME": "银行Ⅱ", "LATEST_DATE": "2026-12-12 00:00:00"},
    # 兼容裸数字：成分报表是这种写法，同一张解析器都要吃
    {"BOARD_CODE": "896", "BOARD_NAME": "白酒", "LATEST_DATE": ""},
    {"BOARD_CODE": "", "BOARD_NAME": "无代码行业"},
]}}

SECTOR_MEMBERS = {"success": True, "result": {"data": [
    {"SECURITY_CODE": "600519", "SECURITY_NAME_ABBR": "贵州茅台", "BOARD_CODE": "896",
     "BOARD_NAME": "白酒", "IS_PRECISE": "1"},
    {"SECURITY_CODE": "000858", "SECURITY_NAME_ABBR": "五粮液", "BOARD_CODE": "896",
     "BOARD_NAME": "白酒", "IS_PRECISE": "0"},
    {"SECURITY_CODE": "600519.SH", "SECURITY_NAME_ABBR": "脏行", "BOARD_CODE": "896",
     "BOARD_NAME": "白酒", "IS_PRECISE": "1"},
]}}

# 「按个股查所属板块」也走同一张报表：用 SECUCODE 过滤，回来的是多行板块
SECTOR_OF_STOCK = {"success": True, "result": {"data": [
    {"SECURITY_CODE": "600519", "SECURITY_NAME_ABBR": "贵州茅台", "BOARD_CODE": "896",
     "BOARD_NAME": "白酒", "IS_PRECISE": "1"},
    {"SECURITY_CODE": "600519", "SECURITY_NAME_ABBR": "贵州茅台", "BOARD_CODE": "1287",
     "BOARD_NAME": "工业金属", "IS_PRECISE": "0"},
]}}


@pytest.mark.parametrize(("raw", "expected"), [
    ("BK0896", "896"), ("bk896", "896"), ("896", "896"), ("BK475", "475"),
    ("006", "6"), ("", ""), ("600519", ""), ("SH600519", ""), ("BK", ""),
])
def test_board_numeric_normalises_both_spellings(raw, expected) -> None:
    assert board_numeric(raw) == expected


def test_parse_sector_directory_restores_bk_prefix() -> None:
    """实测目录返回带前缀 ``BK0736``，成分返回裸数字；两种都要收敛成 ``BKxxxx``。"""
    rows, missing = parse_sector_directory(SECTOR_DIRECTORY)
    assert missing == []
    assert [r["code"] for r in rows] == ["BK0475", "BK0896"]
    assert rows[1]["name"] == "白酒"
    assert rows[1]["latestDate"] is None       # 空串不伪装成日期
    assert rows[0]["latestDate"] == "2026-12-12"
    assert all(r["asOf"] for r in rows)


def test_parse_sector_members_keeps_precise_flag_and_drops_dirty_rows() -> None:
    rows, missing = parse_sector_members(SECTOR_MEMBERS)
    assert missing == []
    assert [r["symbol"] for r in rows] == ["000858", "600519"]   # 非 6 位被丢弃
    assert rows[1]["boardCode"] == "BK0896"
    assert rows[1]["isPrecise"] is True
    assert rows[0]["isPrecise"] is False


def test_parse_sector_of_stock_marks_concept_contamination() -> None:
    rows, _ = parse_sector_members(SECTOR_OF_STOCK)
    assert [(r["boardCode"], r["isPrecise"]) for r in rows] == [
        ("BK0896", True), ("BK1287", False)]


@pytest.mark.asyncio
async def test_client_sector_directory_uses_industry_report() -> None:
    recorder = Recorder(SECTOR_DIRECTORY)
    fetch = await PublicResearchClient(recorder, enabled=True).fetch_sector_directory()
    assert fetch.status == "ok"
    assert fetch.capability == "sector.member"
    assert fetch.symbol == "DIRECTORY"
    url, params = recorder.calls[0]
    assert "datacenter" in url
    assert params["reportName"] == "RPT_INDUSTRY_LIST"
    assert "BOARD_CODE" in params["columns"]


@pytest.mark.asyncio
async def test_client_sector_members_accepts_bk_and_bare_code() -> None:
    recorder = Recorder(SECTOR_MEMBERS)
    client = PublicResearchClient(recorder, enabled=True)
    fetch = await client.fetch_sector_members("bk896")
    assert fetch.status == "ok"
    assert fetch.symbol == "BK0896"
    _, params = recorder.calls[0]
    assert params["reportName"] == "RPT_F10_CORETHEME_BOARDTYPE"
    assert params["filter"] == '(BOARD_CODE="896")'


@pytest.mark.asyncio
async def test_client_sector_rejects_bad_code_and_stays_inert() -> None:
    recorder = Recorder(SECTOR_MEMBERS)
    off = await PublicResearchClient(recorder).fetch_sector_directory()
    assert off.status == "failed"
    assert off.errors[0]["class"] == "disabled"
    bad = await PublicResearchClient(recorder, enabled=True).fetch_sector_members("600519")
    assert bad.status == "failed"
    assert bad.errors[0]["class"] == "bad_request"
    assert recorder.calls == []          # 两种失败都没出网


@pytest.mark.asyncio
async def test_client_sector_empty_report_is_failed_not_ok() -> None:
    empty = await PublicResearchClient(
        Recorder({"success": True, "result": {"data": []}}), enabled=True
    ).fetch_sector_members("896")
    assert empty.status == "failed"
    assert empty.errors[0]["class"] == "empty"
    assert "0 个成分" in empty.errors[0]["message"]


def test_sector_payload_store_keeps_board_code_verbatim(tmp_path: Path) -> None:
    """板块码不是证券代码：落库时不能走 canonical_symbol，否则会被归一成空串。"""
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        rows, _ = parse_sector_members(SECTOR_MEMBERS)
        assert store.upsert_research_payload(
            "sector.member", "BK0896", {"members": rows},
            source="eastmoney_public", as_of="2026-12-14") == 1
        cached = store.research_payload("sector.member", "bk0896")
        assert cached is not None
        assert cached["key"] == "BK0896"
        assert cached["asOf"] == "2026-12-14"
        assert [m["symbol"] for m in cached["payload"]["members"]] == ["000858", "600519"]

        # 同键同日覆盖不新增；不同日各留一份
        store.upsert_research_payload("sector.member", "BK0896",
                                      {"members": rows[:1]},
                                      source="eastmoney_public", as_of="2026-12-14")
        assert len(store.research_payload("sector.member", "BK0896")["payload"]["members"]) == 1
        store.upsert_research_payload("sector.member", "BK0896",
                                      {"members": rows},
                                      source="eastmoney_public", as_of="2026-12-15")
        assert store.research_payload("sector.member", "BK0896")["asOf"] == "2026-12-15"

        # 空键/空能力不写
        assert store.upsert_research_payload("sector.member", "  ", {"members": []},
                                             source="x") == 0
        assert store.research_payload("sector.member", "BK9999") is None
    finally:
        store.close()


# --- 探测 ---------------------------------------------------------------------

class StubResearch:

    def __init__(self, *, fail: str = "") -> None:
        self.fail = fail
        self.seen: list[str] = []

    async def fetch(self, capability: str, symbol: str, *, limit: int = 3):
        self.seen.append(capability)
        if capability == self.fail:
            raise RuntimeError("公共源超时：read timeout")
        return ResearchFetch(
            capability=capability, symbol="600519", status="ok",
            items=[{"asOf": "2026-12-14"}], source="eastmoney_public")

    async def fetch_sector_directory(self, *, limit: int = 100):
        if self.fail == "sector.directory":
            raise RuntimeError("公共源超时：read timeout")
        return ResearchFetch(capability="sector.member", symbol="DIRECTORY",
                             status="ok", items=[{"asOf": "2026-12-14", "code": "BK0475",
                                                  "name": "银行Ⅱ"}],
                             source="eastmoney_public")

    async def fetch_sector_members(self, board: str, *, limit: int = 400):
        return ResearchFetch(capability="sector.member", symbol="BK0896",
                             status="ok",
                             items=[{"asOf": "2026-12-14", "symbol": "600519",
                                     "isPrecise": True}],
                             source="eastmoney_public")


@pytest.mark.asyncio
async def test_probe_public_research_maps_six_cases() -> None:
    client = StubResearch()
    results = await probe_public_research(client, budget_secs=10)
    by_case = {r.case: r for r in results}
    assert set(by_case) == {"PB-13", "PB-14", "PB-15", "PB-16", "PB-17", "PB-18"}
    assert by_case["PB-13"].capability == "fundamental.report"
    assert by_case["PB-14"].capability == "estimate.consensus"
    assert by_case["PB-15"].capability == "valuation.history"
    assert by_case["PB-16"].capability == "news.announcement"
    assert by_case["PB-17"].capability == "sector.member"
    assert by_case["PB-18"].capability == "sector.member"
    assert all(r.status == "ok" for r in results)
    assert all(r.provider == "public_research" for r in results)


@pytest.mark.asyncio
async def test_probe_sector_chain_reports_counts() -> None:
    by_case = {r.case: r for r in await probe_public_research(
        StubResearch(), budget_secs=10)}
    assert "1 个行业板块" in by_case["PB-17"].detail
    assert "1 只成分" in by_case["PB-18"].detail


@pytest.mark.asyncio
async def test_probe_public_research_classifies_failure() -> None:
    results = await probe_public_research(
        StubResearch(fail="valuation.history"), budget_secs=10)
    by_case = {r.case: r for r in results}
    assert by_case["PB-15"].status == "timeout"
    assert by_case["PB-15"].error_class == "timeout"
    assert by_case["PB-13"].status == "ok"
