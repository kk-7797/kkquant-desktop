"""P3 派生规则：证券画像、涨跌停池、复权因子。

派生层只做「拿得到、算得清」的规则，不猜缺失字段：

* 板块、每手股数、涨跌幅限制由证券代码规则决定；
* ST 只有在显式传入 ``is_st`` 时才算 point-in-time，从名称里看到 ST 只当作
  当前快照，历史日期会标 ``pitOk=False``；
* 涨停/跌停价格按「昨收 × (1 ± 涨跌幅)」四舍五入到分，A 股用
  ``ROUND_HALF_UP``，不能用 Python 的银行家舍入；
* 昨收缺失、板块未知、上市天数未知且落在特殊窗口的，输出 ``unknown`` 或
  降级标记，绝不拿默认值硬算。

规则版本写进每行结果（``rule_version``），规则一改旧结果仍可追溯。
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .store import canonical_symbol

__all__ = [
    "LIMIT_RULE_VERSION", "SecurityProfile", "derive_profile",
    "derive_limit_row", "derive_limit_pool", "group_limit_pool_by_date",
    "derive_adj_factors", "classify_board",
]

LIMIT_RULE_VERSION = "cn-limit-1"
_PRICE_TOL = 0.005  # 价格最小变动 0.01，比较时留半个 tick 的浮点误差
_BOARD_LABELS = {
    "main_sh": "沪市主板",
    "main_sz": "深市主板",
    "star": "科创板",
    "chinext": "创业板",
    "bse": "北交所",
    "b_share": "B 股",
    "unknown": "未知板块",
}
_NO_LIMIT_IPO_DAYS = 5
_MAIN_FIRST_DAY_LIMIT = 0.44


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _limit_price(prev_close: float, pct: float, sign: int) -> float:
    raw = Decimal(str(prev_close)) * (Decimal("1") + Decimal(str(pct)) * sign)
    return float(raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _same(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= _PRICE_TOL


def classify_board(symbol: str) -> tuple[str, str]:
    """返回 ``(board, code)``；只认 6 位数字代码，认不出就 ``unknown``。"""
    sym = canonical_symbol(symbol)
    prefix = sym[:4]
    code = sym[4:]
    if len(code) != 6 or not code.isdigit():
        return "unknown", code
    if prefix == "XBEI" or code[0] in ("4", "8") or code.startswith("920"):
        return "bse", code
    if code[:3] in ("688", "689"):
        return "star", code
    if code[:3] in ("300", "301"):
        return "chinext", code
    if code[:3] in ("900", "200"):
        return "b_share", code
    if prefix == "USHA":
        return "main_sh", code
    if prefix == "USZA":
        return "main_sz", code
    return "unknown", code


@dataclass(frozen=True)
class SecurityProfile:
    symbol: str
    board: str
    board_label: str
    is_st: bool | None
    limit_pct: float | None
    limit_pct_source: str
    lot_size: int
    pit_ok: bool
    rule_version: str = LIMIT_RULE_VERSION
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "board": self.board,
            "boardLabel": self.board_label,
            "isSt": self.is_st,
            "limitPct": self.limit_pct,
            "limitPctSource": self.limit_pct_source,
            "lotSize": self.lot_size,
            "pitOk": self.pit_ok,
            "ruleVersion": self.rule_version,
            "warnings": list(self.warnings),
        }


def derive_profile(symbol: str, *, name: str | None = None,
                   is_st: bool | None = None,
                   as_of: str | None = None,
                   listed_days: int | None = None) -> SecurityProfile:
    """由代码 + 可选名称/ST/上市天数推导证券画像。

    ``is_st`` 显式传入才算 PIT；仅从 ``name`` 里识别到 ST 时，``pitOk=False``。
    """
    sym = canonical_symbol(symbol)
    board, _code = classify_board(sym)
    warnings: list[str] = []
    st_source = "unknown"
    resolved_st: bool | None
    if is_st is not None:
        resolved_st = bool(is_st)
        st_source = "explicit"
    elif name:
        text = str(name).upper()
        resolved_st = "ST" in text
        st_source = "name"
        warnings.append("ST 标记由当前名称推断，历史日期不能当作 point-in-time")
    else:
        resolved_st = None
        warnings.append("未提供 is_st/名称，ST 状态未知")

    base_pct: float | None
    if board in ("star", "chinext"):
        base_pct = 0.20
    elif board == "bse":
        base_pct = 0.30
    elif board in ("main_sh", "main_sz", "b_share"):
        base_pct = 0.10
    else:
        base_pct = None
        warnings.append("无法从代码识别板块，涨跌幅限制未知")

    limit_pct = base_pct
    source = "board" if base_pct is not None else "unknown"
    if limit_pct is not None and resolved_st and board in ("main_sh", "main_sz"):
        limit_pct = 0.05
        source = "st"
    if listed_days is not None:
        days = max(0, int(listed_days))
        if days <= _NO_LIMIT_IPO_DAYS and board in ("star", "chinext", "bse"):
            limit_pct = 0.0
            source = "ipo_no_limit"
        elif days <= 1 and board in ("main_sh", "main_sz"):
            limit_pct = _MAIN_FIRST_DAY_LIMIT
            source = "ipo_first_day"
    if board == "unknown":
        lot_size = 0
    elif board == "star":
        lot_size = 200
    else:
        lot_size = 100
    pit_ok = bool(as_of) and st_source == "explicit"
    return SecurityProfile(
        symbol=sym, board=board, board_label=_BOARD_LABELS[board],
        is_st=resolved_st, limit_pct=limit_pct, limit_pct_source=source,
        lot_size=lot_size, pit_ok=pit_ok, warnings=tuple(warnings),
    )


def _seal_type(open_: float | None, high: float | None,
               low: float | None, close: float | None, limit: float) -> str:
    """按日线可证实的程度给出封板形态。

    日线只能证明「一字」和「T 字」；开盘未在涨停价、盘中曾低于涨停价的
    收盘封板，既可能是换手封板，也可能开板后回封，不能仅凭 OHLC 认定
    回封，因此归入 ``normal``，由调用方附带不确定性提示。
    """
    if _same(open_, limit) and _same(high, limit) and _same(low, limit) \
            and _same(close, limit):
        return "one_word"
    if _same(open_, limit) and _same(high, limit) \
            and not _same(low, limit) and _same(close, limit):
        return "t_shape"
    return "normal"


def derive_limit_row(bar: Mapping[str, Any], profile: SecurityProfile, *,
                     prev_close: float | None = None,
                     streak_before: int = 0,
                     has_prior_bar: bool = True,
                     rule_version: str = LIMIT_RULE_VERSION) -> dict[str, Any] | None:
    """派生单个标的单日的涨跌停状态。

    ``prev_close`` 不传时读 ``bar.pre_close/prev_close``；都没有只能返回
    ``unknown``，不能用当日开盘价代替。
    """
    date_text = str(bar.get("date") or bar.get("as_of") or "")[:10]
    close = _num(bar.get("close"))
    if not date_text or close is None:
        return None
    pre = _num(bar.get("pre_close"))
    if pre is None:
        pre = _num(bar.get("prev_close"))
    if pre is None:
        pre = prev_close
    open_ = _num(bar.get("open"))
    high = _num(bar.get("high"))
    low = _num(bar.get("low"))
    volume = _num(bar.get("volume"))

    base = {
        "symbol": profile.symbol,
        "date": date_text,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
        "prevClose": pre,
        "limitPct": profile.limit_pct,
        "ruleVersion": rule_version,
        "board": profile.board,
        "isSt": profile.is_st,
    }
    if volume is not None and volume <= 0:
        return {**base, "limitType": "suspended", "streak": 0,
                "firstBoard": None, "broken": False, "sealType": None,
                "warnings": ["成交量为 0，按停牌处理"]}
    if profile.limit_pct is None:
        return {**base, "limitType": "unknown", "streak": 0,
                "firstBoard": None, "broken": False, "sealType": None,
                "warnings": ["涨跌幅限制未知"]}
    if pre is None or pre <= 0:
        return {**base, "limitType": "unknown", "streak": 0,
                "firstBoard": None, "broken": False, "sealType": None,
                "warnings": ["昨收缺失，无法计算涨跌停价"]}

    up = _limit_price(pre, profile.limit_pct, 1)
    down = _limit_price(pre, profile.limit_pct, -1)
    is_up = close >= up - _PRICE_TOL
    is_down = close <= down + _PRICE_TOL
    up_hit = high is not None and high >= up - _PRICE_TOL
    down_hit = low is not None and low <= down + _PRICE_TOL

    if is_up:
        streak = int(streak_before) + 1
        # 首根 K 线不知道前一天是不是涨停，首板只能是「不知道」而不是 False
        first_board = None if streak == 1 and not has_prior_bar else streak == 1
        seal = _seal_type(open_, high, low, close, up)
        return {**base, "limitType": "up", "limitUp": up, "limitDown": down,
                "streak": streak, "firstBoard": first_board, "broken": False,
                "sealType": seal,
                "warnings": [] if seal != "normal" else [
                    "日线无法确认盘中是否开板，换手涨停/回封需分时数据"]}
    if is_down:
        seal = _seal_type(open_, high, low, close, down)
        return {**base, "limitType": "down", "limitUp": up, "limitDown": down,
                "streak": 0, "firstBoard": False, "broken": False,
                "sealType": seal,
                "warnings": [] if seal != "normal" else [
                    "日线无法确认盘中是否开板，跌停开板/回封需分时数据"]}
    if up_hit:
        return {**base, "limitType": "broken_up", "limitUp": up,
                "limitDown": down, "streak": 0, "firstBoard": False,
                "broken": True, "sealType": None,
                "warnings": ["盘中触及涨停但收盘未封住"]}
    if down_hit:
        return {**base, "limitType": "broken_down", "limitUp": up,
                "limitDown": down, "streak": 0, "firstBoard": False,
                "broken": True, "sealType": None,
                "warnings": ["盘中触及跌停但收盘未封住"]}
    return {**base, "limitType": "none", "limitUp": up, "limitDown": down,
            "streak": 0, "firstBoard": False, "broken": False,
            "sealType": None, "warnings": []}


def derive_limit_pool(
    bars_by_symbol: Mapping[str, Iterable[Mapping[str, Any]]],
    profiles: Mapping[str, SecurityProfile] | None = None,
    *,
    rule_version: str = LIMIT_RULE_VERSION,
) -> list[dict[str, Any]]:
    """按标的逐日推导涨跌停池；输入乱序会先按日期排序。

    ``bars_by_symbol`` 里每个标的至少要有两天的数据才能判断连板/首板；
    只有一天时首板返回 ``None``（不知道前一天是不是涨停），不猜。
    """
    profiles = profiles or {}
    out: list[dict[str, Any]] = []
    for raw_symbol, raw_rows in bars_by_symbol.items():
        sym = canonical_symbol(raw_symbol)
        if not sym:
            continue
        profile = profiles.get(sym) or profiles.get(raw_symbol) \
            or derive_profile(sym)
        bars = [b for b in raw_rows if isinstance(b, Mapping)]
        bars.sort(key=lambda b: str(b.get("date") or b.get("as_of") or "")[:10])
        prev_close: float | None = None
        streak = 0
        has_prior = False
        for bar in bars:
            row = derive_limit_row(
                bar, profile, prev_close=prev_close, streak_before=streak,
                has_prior_bar=has_prior, rule_version=rule_version)
            if row is None:
                continue
            out.append(row)
            streak = int(row.get("streak") or 0)
            close = _num(bar.get("close"))
            if close is not None:
                prev_close = close
            has_prior = True
    out.sort(key=lambda r: (r["date"], r["symbol"]))
    return out


def group_limit_pool_by_date(rows: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("date") or ""), []).append(row)
    return grouped


def derive_adj_factors(events: Iterable[Mapping[str, Any]], *,
                       base: float = 1.0) -> list[dict[str, Any]]:
    """由除权除息事件推累计前复权因子。

    约定：``factor = (昨收 - 每股现金分红) / 昨收 / (1 + 送转比例)``，
    每个事件累乘到 ``base``。缺 ``pre_close`` 或比例非法的行标 ``valid=False``，
    不参与累乘，避免一个坏事件把整条因子序列带偏。
    """
    rows = sorted((e for e in events if isinstance(e, Mapping)),
                  key=lambda e: str(e.get("date") or e.get("ex_date") or "")[:10])
    cumulative = float(base)
    out: list[dict[str, Any]] = []
    for event in rows:
        date_text = str(event.get("date") or event.get("ex_date") or "")[:10]
        pre = _num(event.get("pre_close"))
        cash = _num(event.get("cash_div")) or 0.0
        split = _num(event.get("split_ratio")) or 0.0
        item: dict[str, Any] = {
            "date": date_text, "preClose": pre, "cashDiv": cash,
            "splitRatio": split, "factor": None, "cumulative": None,
            "valid": False, "ruleVersion": LIMIT_RULE_VERSION, "warnings": [],
        }
        if not date_text:
            item["warnings"].append("缺少除权日")
        elif pre is None or pre <= 0:
            item["warnings"].append("昨收缺失或非正，无法计算复权因子")
        elif cash < 0 or split <= -1:
            item["warnings"].append("现金分红为负或送转比例非法")
        else:
            factor = (pre - cash) / pre / (1 + split)
            cumulative *= factor
            item.update({"factor": round(factor, 10),
                         "cumulative": round(cumulative, 10), "valid": True})
        out.append(item)
    return out
