"""W5-2 测试：一句话 → 策略草稿（意图识别 / 假设必填 / 沙箱必过）。

DoD 两条：
1. 生成的策略 100% 过沙箱；
2. 未填假设不允许保存。
"""
from __future__ import annotations

import ast

import pytest

from quant_desk.strategy.draft import (
    ASSUMPTION_SPECS,
    DraftClarifyError,
    DraftRequest,
    DraftSaveRequest,
    build_draft,
    build_save_payload,
    parse_prompt,
    validate_assumptions,
)
from quant_desk.strategy.loader import ast_audit, strip_legacy_bt_import
from quant_desk.strategy.templates import TEMPLATES, generate_from_template

# 覆盖四类信号的典型原话，加上带噪声/越界/无标的的说法
PROMPTS = [
    "5 日 20 日均线金叉买入",
    "RSI 超卖 25 买入",
    "布林上轨突破买入",
    "MACD 金叉",
    "用 60 日线上穿 120 日线，止损 3%",
    "MACD 12 26 9 金叉，满仓干",
    "RSI 14 超买 80 卖出",
    "布林带 20 日 2 倍标准差，突破上轨就买",
    "均线 10/30 死叉卖出",
    "rsi 6 超卖 10 抄底",
    "上证指数 5 分钟 KDJ 的 J 值小于 5 买入，大于 80 卖出 沪深300ETF",
]


# --- 意图识别 ---------------------------------------------------------------

@pytest.mark.parametrize("prompt,expected", [
    ("5 日 20 日均线金叉", "sma_cross"),
    ("RSI 超卖 25 买入", "rsi_reversal"),
    ("布林上轨突破", "boll_breakout"),
    ("MACD 金叉", "macd_cross"),
    ("均线 GoldCross", "sma_cross"),   # 只靠 ma/均线命中
    ("KDJ 的 J 值小于 5 买入、大于 80 卖出", "kdj_reversal"),
])
def test_parse_intent(prompt: str, expected: str):
    assert parse_prompt(prompt)["intent"] == expected


def test_unrecognized_prompt_asks_instead_of_guessing():
    with pytest.raises(DraftClarifyError) as ctx:
        parse_prompt("帮我赚钱")
    assert ctx.value.questions, "认不出意图时必须给出可选的表达方向"
    assert "均线" in ctx.value.questions[0]


def test_first_mentioned_signal_wins():
    # 同一句话里同时提了均线和 RSI：谁先说就按谁生成，避免随机选
    parsed = parse_prompt("均线金叉时，再看 RSI 是否超卖")
    assert parsed["intent"] == "sma_cross"


# --- 参数解析与越界收敛 -----------------------------------------------------

def test_rsi_params_parsed():
    parsed = parse_prompt("RSI 6 超卖 25 买入")
    assert parsed["params"]["period"] == 6
    assert parsed["params"]["oversold"] == 25


def test_kdj_j_thresholds_and_period_parsed():
    parsed = parse_prompt("KDJ(9,3,3) 的 J 值小于 5 买入，J 值大于 80 卖出")
    assert parsed["params"] == {
        "period": 9, "k_smooth": 3, "d_smooth": 3,
        "j_buy": 5.0, "j_sell": 80.0,
    }


def test_kdj_clause_without_repeating_j_value():
    parsed = parse_prompt("KDJ J 值小于 5 买入，大于 80 卖出")
    assert parsed["params"]["j_buy"] == 5.0
    assert parsed["params"]["j_sell"] == 80.0


def test_index_and_etf_are_not_confused():
    """上证指数是参考信号，不能被当成交易标的；交易标的应落沪深300ETF。"""
    draft = build_draft(DraftRequest(
        prompt="根据上证指数5分钟K线的KDJ J值，小于5买入沪深300ETF，大于80卖出"))
    by_key = {a.key: a for a in draft.assumptions}
    assert by_key["symbol"].value == "510300"
    assert by_key["timeframe"].value == "5分钟"
    assert any("不能把上证指数" in n for n in draft.notes)


def test_out_of_range_param_clamped_with_note():
    parsed = parse_prompt("RSI 超卖 95 买入")
    spec = TEMPLATES["rsi_reversal"].params["oversold"]
    assert parsed["params"]["oversold"] == spec["max"]
    assert any("超出范围" in n for n in parsed["notes"])


def test_sma_fast_slow_swapped_when_reversed():
    parsed = parse_prompt("20 日 5 日均线金叉")
    assert parsed["params"]["fast"] < parsed["params"]["slow"]
    assert any("对调" in n for n in parsed["notes"])


def test_explicit_params_win_over_text():
    parsed = parse_prompt("RSI 超卖 25 买入", {"oversold": 18})
    assert parsed["params"]["oversold"] == 18


def test_unsupported_features_are_stated_not_faked():
    parsed = parse_prompt("RSI 超卖 25 买入，止损 3%，做空")
    joined = " ".join(parsed["notes"])
    assert "止损" in joined and "做空" in joined


# --- 假设必填 ---------------------------------------------------------------

def test_all_assumption_keys_required():
    assert [s["key"] for s in ASSUMPTION_SPECS] == [
        "market", "symbol", "timeframe", "sample", "capital", "fee"]


def test_symbol_has_no_default():
    # 猜错标的会让整份回测数字失去意义，所以故意不给默认值
    symbol = next(s for s in ASSUMPTION_SPECS if s["key"] == "symbol")
    assert symbol["default"] == ""


def test_validate_assumptions_lists_missing_keys():
    # 标的可留空（策略可自带标的），其余五项仍是必填
    assert validate_assumptions({}) == [
        "market", "timeframe", "sample", "capital", "fee"]
    full = {s["key"]: "x" for s in ASSUMPTION_SPECS}
    assert validate_assumptions(full) == []


def test_draft_marks_inferred_values():
    draft = build_draft(DraftRequest(prompt="RSI 超卖 25 买入 600000"))
    by_key = {a.key: a for a in draft.assumptions}
    assert by_key["symbol"].value == "600000"
    assert by_key["symbol"].source == "user"
    assert by_key["market"].source == "inferred"
    assert draft.missing == []


def test_draft_missing_symbol_when_not_stated():
    draft = build_draft(DraftRequest(prompt="RSI 超卖 25 买入"))
    assert "symbol" in draft.missing


# --- 保存闸门 ---------------------------------------------------------------

def test_save_allows_missing_symbol():
    # 标的留空 = 由策略自带标的；保存不再被 symbol 拦下
    payload = build_save_payload(DraftSaveRequest(prompt="RSI 超卖 25 买入"))
    assert payload.ok
    assert payload.params["assumptions"]["symbol"] == ""


def test_save_ok_when_assumptions_filled():
    payload = build_save_payload(DraftSaveRequest(
        prompt="RSI 超卖 25 买入 600000",
        assumptions={"market": "A股", "symbol": "600000", "timeframe": "日线",
                     "sample": "最近 250 个交易日", "capital": "100 万元",
                     "fee": "万三（0.03%）"},
    ))
    assert payload.ok and payload.sandbox.passed
    assert payload.params["assumptions"]["symbol"] == "600000"
    assert payload.params["oversold"] == 25


def test_save_rejected_when_edited_code_unsafe():
    payload = build_save_payload(DraftSaveRequest(
        prompt="RSI 超卖 25 买入 600000",
        assumptions={"symbol": "600000"},
        code="import os\nos.system('rm -rf /')",
    ))
    assert not payload.ok
    assert "沙箱" in payload.error


# --- DoD：生成的策略 100% 过沙箱且能被 loader 接受 ---------------------------

@pytest.mark.parametrize("prompt", PROMPTS)
def test_every_draft_passes_sandbox(prompt: str):
    draft = build_draft(DraftRequest(prompt=prompt))
    assert draft.sandbox.passed, draft.sandbox.errors
    # 过了沙箱还要能过 loader 的 AST 审计，否则"能存不能跑"
    assert ast_audit(ast.parse(draft.code)) is None


@pytest.mark.parametrize("name", list(TEMPLATES))
def test_template_code_has_no_import(name: str):
    code, _ = generate_from_template(name, {})
    assert "import" not in code
    assert ast_audit(ast.parse(code)) is None


def test_legacy_template_import_is_stripped():
    code, _ = generate_from_template("sma_cross", {})
    legacy = "import backtrader as bt\n" + code
    stripped = strip_legacy_bt_import(legacy)
    assert "backtrader" not in stripped
    assert ast_audit(ast.parse(stripped)) is None


def test_legacy_strip_only_allows_that_one_statement():
    code = "import os\nx = 1"
    assert ast_audit(ast.parse(strip_legacy_bt_import(code))) is not None


def test_audit_rejects_dynamic_getattr_names():
    """getattr(x, "__cla" + "ss__") 这类动态拼接曾经能绕过黑名单（RCE 逃逸路径）。"""
    code = 'cls = getattr((), "__cla" + "ss__")'
    assert ast_audit(ast.parse(code)) is not None


def test_audit_allows_constant_getattr_names():
    """字面量属性名仍然可用（只是黑名单里的名字拒绝），不影响正常策略写法。"""
    code = 'value = getattr(self, "weight", 0.0)'
    assert ast_audit(ast.parse(code)) is None


def test_audit_rejects_constant_dangerous_getattr():
    code = 'base = getattr((), "__bases__")'
    assert ast_audit(ast.parse(code)) is not None

