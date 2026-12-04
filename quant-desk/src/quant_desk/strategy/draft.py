"""本地 AI「一句话 → 策略草稿」（W5-2，方案 4.5.1 的本地版）。

为什么不用云端 LLM：M4 的出口是「断网、不登录也能把一句话变成可回测的草稿」，
所以这一层必须是**确定性解析 + 模板生成**——不联网、不花钱、结果可复现，
而且生成的代码天然只由内置模板产出，沙箱校验 100% 通过不是靠运气。

三条硬规则：
1. **不猜**：认不出用户想做哪类信号，就返回 `clarify` 问题，不编一个策略糊弄过去。
2. **假设必填**：市场 / 周期 / 样本区间 / 资金 / 手续费五项必须确认；标的可留空
   （有些策略自带选股逻辑，留空时由引擎在运行/回测时读取策略自带标的）。
   缺必填项 `validate_assumptions()` 不放过，保存入口直接 400。
   推断出来的值要标 `source="inferred"`，让用户改之前知道这是模型替他做的决定。
3. **认得就说、认不得也说**：草稿不含止损/做空/杠杆等逻辑时，在 `notes` 里写清楚，
   而不是让用户以为"AI 生成的策略一定有止损"。
"""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .models import SandboxCheckResult
from .sandbox import check_sandbox
from .templates import TEMPLATES, generate_from_template

__all__ = [
    "ASSUMPTION_SPECS",
    "AssumptionItem",
    "AssumptionsMissing",
    "DraftClarifyError",
    "DraftRequest",
    "DraftResponse",
    "DraftSavePayload",
    "DraftSaveRequest",
    "build_draft",
    "build_save_payload",
    "parse_prompt",
    "validate_assumptions",
]

Intent = Literal["sma_cross", "rsi_reversal", "boll_breakout", "macd_cross", "kdj_reversal"]

# --- 假设清单 -------------------------------------------------------------
# required=True 的含义是"没有值就不许保存"，不是"必须有默认值"。
# 标的代码可以是空：有些策略自带选股逻辑，运行/回测时再解析；
# 但普通策略留空则会在启动/回测入口被明确拒绝，不会默认猜一个标的。
ASSUMPTION_SPECS: tuple[dict[str, Any], ...] = (
    {"key": "market", "label": "市场", "default": "A股", "hint": "A股 / 港股 / 美股"},
    {"key": "symbol", "label": "标的代码", "default": "", "required": False,
     "hint": "6 位代码，如 600000；留空 = 开盘自动选股（全A成交额前 50）"},
    {"key": "timeframe", "label": "K线周期", "default": "日线", "hint": "日线 / 60分钟 / 周线"},
    {"key": "sample", "label": "回测样本区间", "default": "最近 250 个交易日", "hint": "决定回测覆盖多长时间"},
    {"key": "capital", "label": "初始资金", "default": "100 万元", "hint": "影响手数与仓位"},
    {"key": "fee", "label": "手续费", "default": "万三（0.03%）", "hint": "含佣金，未含印花税"},
)

_REQUIRED_KEYS = tuple(
    spec["key"] for spec in ASSUMPTION_SPECS if spec.get("required", True))


class AssumptionItem(BaseModel):
    key: str
    label: str
    value: str = ""
    required: bool = True
    # inferred=模型/默认值推断，user=用户原话或入参给的，missing=缺
    source: Literal["inferred", "user", "missing"] = "inferred"
    hint: str = ""


class DraftClarifyError(ValueError):
    """认不出意图：只返回问题，不返回草稿。"""

    def __init__(self, questions: list[str], recognized: list[str] | None = None) -> None:
        super().__init__("；".join(questions))
        self.questions = questions
        self.recognized = recognized or []


class DraftRequest(BaseModel):
    prompt: str = Field(..., min_length=2, description="用户原话")
    market: str | None = None
    symbol: str | None = None
    timeframe: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, str] = Field(default_factory=dict)


class DraftSaveRequest(DraftRequest):
    """保存草稿：假设必须补齐；允许用户改过代码（改过也要重新过沙箱）。"""

    name: str | None = None
    description: str = ""
    code: str | None = Field(None, description="用户改过的代码；为空则按原话重新生成")
    tags: list[str] = Field(default_factory=list)
    source: Literal["octop", "web", "cli"] = "web"
    auto_backtest: bool = Field(False, description="是否立刻回测（离线样例数据未就绪时保持 False）")


class BacktestHint(BaseModel):
    market: str
    code: str
    count: int = 250
    interval: str = "day"


class AssumptionsMissing(ValueError):
    """假设没填齐：保存被拒绝。"""

    def __init__(self, missing: list[str], labels: list[str]) -> None:
        super().__init__("未填假设：" + "、".join(labels))
        self.missing = missing
        self.labels = labels


class DraftSavePayload(BaseModel):
    """保存草稿的中间结果：把所有"能不能存"的判断收在一处，API 层只做转述。"""

    ok: bool
    code: str
    sandbox: SandboxCheckResult
    params: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, str] = Field(default_factory=dict)
    explanation: str = ""
    name: str = ""
    missing: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str = ""


class DraftResponse(BaseModel):
    ok: bool = True
    intent: Intent
    intent_label: str
    template: str
    name: str
    code: str
    explanation: str
    params: dict[str, Any]
    sandbox: SandboxCheckResult
    assumptions: list[AssumptionItem]
    missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    backtest: BacktestHint


# --- 意图与参数抽取 -------------------------------------------------------

_INTENT_RULES: tuple[tuple[Intent, tuple[str, ...], str], ...] = (
    ("rsi_reversal", (r"rsi", "超卖", "超买", "均值回归", "反转"), "RSI 反转"),
    ("kdj_reversal", (r"kdj", "j值", "j 值", "随机指标", "kdj指标"), "KDJ 反转"),
    # "MA" 用词边界，否则 "MACD" 会被当成均线信号，抢在 MACD 前面命中
    ("sma_cross", ("均线", "日线", "金叉", "死叉", "上穿", "下穿", r"ma\d+", r"\bma\b"), "双均线交叉"),
    ("boll_breakout", ("布林", "boll", "上轨", "下轨"), "布林带突破"),
    ("macd_cross", ("macd",), "MACD 金叉"),
)

# 草稿不含这些逻辑，出现时明确告知（不假装支持）
_UNSUPPORTED_NOTES: tuple[tuple[str, str], ...] = (
    ("止损", "草稿未包含止损逻辑：均线/RSI 模板只做反向信号离场"),
    ("止盈", "草稿未包含止盈逻辑"),
    ("做空", "草稿只做多，不支持做空"),
    ("杠杆", "草稿不含杠杆与融资"),
    ("加仓", "草稿是一次性建仓，不加减仓"),
    ("减仓", "草稿是一次性建仓，不加减仓"),
    ("高频", "草稿基于 K 线收盘，不适用于高频/盘口"),
    ("盘口", "草稿不使用盘口数据"),
    ("tick", "草稿不使用 tick 数据"),
)

_NUM = r"(\d+(?:\.\d+)?)"


def _first_position(text: str, words: tuple[str, ...]) -> int | None:
    """取最早出现的位置：先说的信号优先，不做随机/优先级硬编码。"""
    positions: list[int] = []
    for word in words:
        pattern = word if "\\" in word else re.escape(word)
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if m:
            positions.append(m.start())
    return min(positions) if positions else None


def _clamp(value: float, lo: float, hi: float) -> tuple[float, bool]:
    if value < lo:
        return lo, True
    if value > hi:
        return hi, True
    return value, False


def _num(text: str, pattern: str) -> float | None:
    m = re.search(pattern, text, flags=re.IGNORECASE)
    return float(m.group(1)) if m else None


def _numbers(text: str) -> list[int]:
    return [int(float(x)) for x in re.findall(_NUM, text)]


def parse_prompt(prompt: str, params_in: dict[str, Any] | None = None) -> dict[str, Any]:
    """把中文原话解析成 (intent, params, notes)。认不出意图抛 DraftClarifyError。"""
    text = prompt.strip()
    low = text.lower()
    params_in = params_in or {}

    hits: list[tuple[int, Intent, str]] = []
    for intent, words, _label in _INTENT_RULES:
        pos = _first_position(low, words)
        if pos is not None:
            hits.append((pos, intent, words[0]))
    if not hits:
        raise DraftClarifyError(
            ["没认出想用哪类信号。可以说：5日/20日均线金叉、RSI 超卖 25 买入、布林上轨突破、MACD 金叉。"]
        )
    hits.sort(key=lambda x: x[0])
    intent: Intent = hits[0][1]

    notes: list[str] = []
    params: dict[str, Any] = {}

    if intent == "rsi_reversal":
        period = _num(low, r"rsi\s*[（(]?\s*" + _NUM) or _num(low, _NUM + r"\s*日?\s*rsi")
        oversold = _num(low, "超卖" + r"[^\d]{0,6}" + _NUM)
        overbought = _num(low, "超买" + r"[^\d]{0,6}" + _NUM)
        if period:
            params["period"] = int(period)
        if oversold:
            params["oversold"] = int(oversold)
        if overbought:
            params["overbought"] = int(overbought)
        spec = TEMPLATES["rsi_reversal"].params
        for key in ("period", "oversold", "overbought"):
            if key in params:
                v, clamped = _clamp(float(params[key]), spec[key]["min"], spec[key]["max"])
                params[key] = int(v)
                if clamped:
                    notes.append(f"{spec[key]['label']} {params[key]} 超出范围，已取边界值")

    elif intent == "sma_cross":
        # "60 日线上穿 120 日线" / "5 日 20 日均线金叉" / "均线 10/30 死叉"
        sep = r"(?:和|与|、|/|,|，|上穿|下穿|穿|金叉|死叉)?"
        pair = (
            re.search(_NUM + r"\s*日?\s*(?:均线|线)?\s*(?:和|与|、|/|,|，|上穿|下穿|穿)\s*"
                      + _NUM + r"\s*日?\s*(?:均线|线)", low)
            or re.search(_NUM + r"\s*日?\s*(?:均线|线)\s*" + sep + r"\s*" + _NUM + r"\s*日?\s*(?:均线|线)", low)
        )
        fast = slow = None
        if pair:
            fast, slow = float(pair.group(1)), float(pair.group(2))
        else:
            single = re.findall(_NUM + r"\s*日?\s*(?:均线|线)", low)
            if len(single) >= 2:
                fast, slow = float(single[0]), float(single[1])
            else:
                nums = _numbers(low)
                if len(nums) >= 2:
                    fast, slow = float(nums[0]), float(nums[1])
        if fast is not None:
            params["fast"] = int(fast)
        if slow is not None:
            params["slow"] = int(slow)
        spec = TEMPLATES["sma_cross"].params
        for key in ("fast", "slow"):
            if key in params:
                v, clamped = _clamp(float(params[key]), spec[key]["min"], spec[key]["max"])
                params[key] = int(v)
                if clamped:
                    notes.append(f"{spec[key]['label']} {params[key]} 超出范围，已取边界值")
        if "fast" in params and "slow" in params and params["fast"] >= params["slow"]:
            # 快线不能慢于慢线，否则"金叉"语义反了
            params["fast"], params["slow"] = params["slow"], params["fast"]
            notes.append("快线周期不小于慢线，已对调两个周期")

    elif intent == "boll_breakout":
        period = _num(low, _NUM + r"\s*日?\s*(?:布林|boll)") or _num(low, r"(?:布林|boll)" + r"[^\d]{0,6}" + _NUM)
        dev = _num(low, _NUM + r"\s*倍")
        if period:
            params["period"] = int(period)
        if dev:
            params["devfactor"] = float(dev)

    elif intent == "macd_cross":
        nums = _numbers(low)
        if len(nums) >= 3:
            params["fast"], params["slow"], params["signal"] = (
                int(nums[0]), int(nums[1]), int(nums[2]))

    elif intent == "kdj_reversal":
        triple = re.search(
            r"kdj\s*[（(]?\s*" + _NUM + r"\s*[,，/ ]\s*" + _NUM
            + r"\s*[,，/ ]\s*" + _NUM, low)
        if triple:
            params["period"] = int(float(triple.group(1)))
            params["k_smooth"] = int(float(triple.group(2)))
            params["d_smooth"] = int(float(triple.group(3)))
        else:
            period = _num(low, r"kdj\s*[（(]?\s*" + _NUM)
            if period:
                params["period"] = int(period)
        j_buy = (
            _num(low, r"j\s*值?\s*(?:小于等于|小于|低于|≤|<)\s*" + _NUM)
            or _num(low, r"j\s*值?\s*(?:在)?\s*" + _NUM + r"\s*(?:以下|之下)")
            or _num(low, r"(?:小于等于|小于|低于)\s*" + _NUM + r"[^\d]{0,6}(?:买入|买)")
        )
        j_sell = (
            _num(low, r"j\s*值?\s*(?:大于等于|大于|高于|≥|>)\s*" + _NUM)
            or _num(low, r"j\s*值?\s*(?:在)?\s*" + _NUM + r"\s*(?:以上|之上)")
            or _num(low, r"(?:大于等于|大于|高于)\s*" + _NUM + r"[^\d]{0,6}(?:卖出|卖)")
        )
        if j_buy is not None:
            params["j_buy"] = float(j_buy)
        if j_sell is not None:
            params["j_sell"] = float(j_sell)
        spec = TEMPLATES["kdj_reversal"].params
        for key in ("period", "k_smooth", "d_smooth", "j_buy", "j_sell"):
            if key in params:
                v, clamped = _clamp(
                    float(params[key]), spec[key]["min"], spec[key]["max"])
                params[key] = v
                if spec[key]["type"] == "int":
                    params[key] = int(v)
                if clamped:
                    notes.append(f"{spec[key]['label']} {params[key]} 超出范围，已取边界值")
        if ("j_buy" in params and "j_sell" in params
                and params["j_buy"] >= params["j_sell"]):
            params["j_buy"], params["j_sell"] = (
                spec["j_buy"]["default"], spec["j_sell"]["default"])
            notes.append("J 买入线不低于卖出线，已回退为默认 5 / 80")

    # 用户显式传的 params 优先于文本解析（前端表单改过的值不能被重新解析覆盖）
    params.update({k: v for k, v in params_in.items() if k in TEMPLATES[intent].params})

    # 跨标的口径必须说清楚：现有单标的模板只能拿「交易标的自身」的 K 线算指标。
    if ("上证指数" in low and any(w in low for w in ("沪深300", "etf", "ETF"))):
        notes.append(
            "本机单标的模板按交易标的自身 K 线计算 KDJ：会买入沪深300ETF，"
            "但暂时不能把上证指数的 K 线作为第二个数据源驱动它；"
            "如果必须用指数信号，需要双标的回测/运行，当前草稿不冒充已支持。")
    if intent == "kdj_reversal" and any(w in low for w in ("调优", "优化", "自动", "回测")):
        notes.append(
            "J 买入/卖出线已参数化为 j_buy / j_sell，可在回测页选「KDJ 反转」做参数扫描；"
            "生成草稿时不会自动改参数，避免拿未来数据调参。")

    low_all = text.lower()
    for kw, note in _UNSUPPORTED_NOTES:
        if kw in low_all and note not in notes:
            notes.append(note)
    return {"intent": intent, "params": params, "notes": notes}


# --- 假设 ----------------------------------------------------------------

_SYMBOL_ALIASES: tuple[tuple[str, str], ...] = (
    ("沪深300etf", "510300"),
    ("沪深300", "510300"),
    ("沪深300etf基金", "510300"),
    ("上证50etf", "510050"),
    ("中证500etf", "510500"),
    ("创业板etf", "159915"),
    ("科创50etf", "588000"),
    ("红利etf", "510880"),
)


def _symbol_from_prompt(prompt: str) -> str:
    """从原话里取交易标的：优先 6 位代码，其次常见 ETF 中文简称。

    上证指数只作为参考信号时不能当成交易标的，所以不放进别名表；
    否则用户说「上证指数判断、买沪深300ETF」会被错误地拿指数去下单。
    """
    code = re.search(r"(?<!\d)(\d{6})(?!\d)", prompt)
    if code:
        return code.group(1)
    low = prompt.lower()
    for alias, symbol in _SYMBOL_ALIASES:
        if alias in low:
            return symbol
    return ""


def _timeframe_from_prompt(prompt: str) -> str:
    """识别 5分钟 / 60分钟 / 日线 / 周线；认不出就返回空串交给默认值。"""
    m = re.search(r"(\d+)\s*(?:分钟|min)", prompt, flags=re.IGNORECASE)
    if m:
        return f"{int(m.group(1))}分钟"
    for word in ("周线", "月线", "日线"):
        if word in prompt:
            return word
    return ""


def _build_assumptions(req: DraftRequest, prompt: str) -> list[AssumptionItem]:
    explicit = {k: str(v).strip() for k, v in (req.assumptions or {}).items() if str(v).strip()}
    symbol_from_prompt = _symbol_from_prompt(prompt)
    timeframe_from_prompt = _timeframe_from_prompt(prompt)
    items: list[AssumptionItem] = []
    for spec in ASSUMPTION_SPECS:
        key = spec["key"]
        value = ""
        source: Literal["inferred", "user", "missing"] = "inferred"

        if key in explicit:
            value, source = explicit[key], "user"
        elif key == "market" and req.market:
            value, source = req.market, "user"
        elif key == "symbol" and req.symbol:
            value, source = req.symbol, "user"
        elif key == "timeframe" and req.timeframe:
            value, source = req.timeframe, "user"
        elif key == "symbol" and symbol_from_prompt:
            value, source = symbol_from_prompt, "user"
        elif key == "timeframe" and timeframe_from_prompt:
            value, source = timeframe_from_prompt, "user"
        elif spec["default"]:
            value, source = str(spec["default"]), "inferred"
        else:
            source = "missing"

        items.append(AssumptionItem(
            key=key, label=spec["label"], value=value,
            required=bool(spec.get("required", True)), source=source,
            hint=spec["hint"]))
    return items


def validate_assumptions(assumptions: dict[str, str] | list[AssumptionItem]) -> list[str]:
    """返回缺失/空白的假设 key 列表；空列表表示可以保存。"""
    if isinstance(assumptions, list):
        values = {a.key: a.value.strip() for a in assumptions}
    else:
        values = {str(k): str(v).strip() for k, v in (assumptions or {}).items()}
    return [key for key in _REQUIRED_KEYS if not values.get(key)]


# --- 生成草稿 -------------------------------------------------------------

def build_draft(req: DraftRequest) -> DraftResponse:
    parsed = parse_prompt(req.prompt, req.params)
    intent: Intent = parsed["intent"]
    meta = TEMPLATES[intent]
    params = parsed["params"]
    code, base_explanation = generate_from_template(intent, params)
    sandbox = check_sandbox(code)
    if not sandbox.passed:
        # 内置模板生成的代码不该失败；一旦失败说明模板被改坏了，直接暴露而不是继续保存
        raise DraftClarifyError(
            [f"模板 {intent} 生成的代码没通过沙箱，已阻止保存：{'; '.join(sandbox.errors)}"]
        )

    compressed = "，".join(f"{k}={v}" for k, v in params.items())
    name = f"{meta.label}" + (f"（{compressed}）" if compressed else "")
    explanation = (
        f"{base_explanation}。原始想法：{req.prompt.strip()}"
    )
    assumptions = _build_assumptions(req, req.prompt)
    missing = [a.key for a in assumptions if not a.value.strip()]
    backtest_code = (req.symbol
                     or next((a.value for a in assumptions if a.key == "symbol"), "")
                     or "")
    backtest_market = "USHA"
    for a in assumptions:
        if a.key == "market" and a.value:
            backtest_market = {"A股": "USHA", "港股": "HKEX", "美股": "US"}.get(a.value, "USHA")
    timeframe_value = next(
        (a.value for a in assumptions if a.key == "timeframe"), "日线")
    backtest_interval = {
        "5分钟": "5m", "15分钟": "15m", "30分钟": "30m",
        "60分钟": "60m", "周线": "week", "月线": "month",
    }.get(timeframe_value, "day")

    return DraftResponse(
        ok=True,
        intent=intent,
        intent_label=meta.label,
        template=intent,
        name=name,
        code=code,
        explanation=explanation,
        params=params,
        sandbox=sandbox,
        assumptions=assumptions,
        missing=missing,
        notes=list(parsed["notes"]),
        backtest=BacktestHint(market=backtest_market, code=backtest_code,
                              count=250, interval=backtest_interval),
    )


def build_save_payload(req: DraftSaveRequest) -> DraftSavePayload:
    """能不能保存的两道闸门集中在这里：

    1. 代码必须过沙箱（客户端改过 code 也重新校验）；
    2. 六项假设必须全部有值。
    顺序上先查代码再查假设——代码本身不合法时，讨论假设没有意义。
    """
    draft = build_draft(req)
    code = req.code or draft.code
    sandbox = check_sandbox(code)

    assumption_values = {a.key: a.value.strip() for a in draft.assumptions}
    missing = validate_assumptions(assumption_values)
    params = dict(draft.params)
    # 记下来源模板：逐项回滚参数时要靠它重新生成代码（否则参数改了、代码没改）
    params["template"] = draft.template
    params["assumptions"] = assumption_values

    if not sandbox.passed:
        return DraftSavePayload(
            ok=False, code=code, sandbox=sandbox, params=params,
            assumptions=assumption_values, explanation=draft.explanation,
            name=(req.name or draft.name)[:100], missing=missing,
            warnings=draft.notes,
            error=f"沙箱校验失败：{'; '.join(sandbox.errors)}",
        )
    if missing:
        labels = [a.label for a in draft.assumptions if a.key in missing]
        raise AssumptionsMissing(missing, labels)

    return DraftSavePayload(
        ok=True, code=code, sandbox=sandbox, params=params,
        assumptions=assumption_values, explanation=draft.explanation,
        name=(req.name or draft.name)[:100], warnings=draft.notes,
    )
