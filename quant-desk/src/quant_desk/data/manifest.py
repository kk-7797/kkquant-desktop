"""策略数据契约（manifest）：声明 + 校验 + 默认推断。

契约解决的是「策略到底要什么数据」这个此前没人回答的问题：

* 存量策略零改动——没有声明时按 ``bar.daily`` 推断，跑出来的结果必须逐位不变；
* 新策略可以声明 ``required`` / ``optional``，但必须是能力词表里的 ID；
* 运行时只认契约，不认某个网关的接口名，换源时策略不用改。

本模块**不查可用性**（那是 ``gate.py`` 的事），只负责把用户/AI 给的东西
规范化成一份可存档的 JSON，并在明显不自洽时直接拒绝，避免坏契约落库。
"""
from __future__ import annotations

from typing import Any

from .catalog import CAPABILITY_BY_ID

__all__ = [
    "MANIFEST_SCHEMA_VERSION", "DEFAULT_CAPABILITY", "RUNTIME_CAPABILITIES",
    "BACKTEST_RUNTIME_CAPABILITIES", "SIM_LIVE_RUNTIME_CAPABILITIES",
    "MAX_RUNTIME_BARS", "ManifestError", "infer_manifest", "normalize_manifest",
    "runtime_unsupported",
]

MANIFEST_SCHEMA_VERSION = 1
DEFAULT_CAPABILITY = "bar.daily"
# P1 运行窗口上限：再长就超出单次 tick 的取数与回放预算，契约里超过它要拦，
# 不能悄悄按 200 根跑（那等于少给预热数据，指标会算错）。
MAX_RUNTIME_BARS = 2000
# P3b 运行时能真正注入策略的能力：单标的日线，加上按日展开到数据线上的
# limit.pool / profile.security。其它能力即使网关有，也还不能送到策略里——
# 契约里出现就必须显式拒绝，不能拿 K 线冒充。
RUNTIME_CAPABILITIES = frozenset({
    DEFAULT_CAPABILITY, "limit.pool", "profile.security",
})
# 回测与模拟/实盘都可以把 A 股目录展开成多标的 data feed；区别在运行层：
# 回测一次跑完整段历史，模拟/实盘每个 tick 重放历史后只执行最后一根 bar 的
# 信号。``RUNTIME_CAPABILITIES`` 仍保留为「单标的投递」的基础集合。
BACKTEST_RUNTIME_CAPABILITIES = RUNTIME_CAPABILITIES | frozenset({"universe.cn"})
# 模拟/实盘另加板块成分：公开源只有**当日**成分快照，用它跑历史回测等于用今天的
# 成分回测过去（成分漂移 + 幸存者偏差），所以回测不开放，只有 sim/live 可以把
# 一个板块展成当日标的池。
SIM_LIVE_RUNTIME_CAPABILITIES = RUNTIME_CAPABILITIES | frozenset({
    "universe.cn", "sector.member"})

_ADJUSTS = ("none", "forward", "backward")
_ALIGNMENTS = ("open", "close")
_DECISION_TIMES = ("open", "close", "intraday")
_UNIVERSE_KINDS = ("list", "auto", "sector")
_MAX_SYMBOLS = 500

# 参数里常见的「慢线周期」写法：默认历史长度要够慢线回看，否则策略一启动就
# 因为窗口不足算不出信号。取不到就退回 60 根。
_SLOW_KEYS = (
    "slow_period", "slow", "slow_window", "long_period", "long_window",
    "slow_ma", "long_ma", "n_slow", "slow_n",
)


class ManifestError(ValueError):
    """契约不合法。``code`` 供 API 直接回给前端，``field`` 指出出错位置。"""

    def __init__(self, code: str, message: str, *, field: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


def _positive_int(value: Any, *, default: int, minimum: int = 1,
                  maximum: int = 20000) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if number < minimum:
        return default
    return min(number, maximum)


def _slow_period(params: dict[str, Any] | None) -> int | None:
    data = params or {}
    for key in _SLOW_KEYS:
        if key not in data:
            continue
        try:
            value = int(data[key])
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return None


def _symbols_from_params(params: dict[str, Any] | None) -> list[str]:
    """从既有参数里找标的：params.symbol 或 params.assumptions.symbol。"""
    data = params or {}
    found: list[str] = []
    raw = data.get("symbol")
    if isinstance(raw, str) and raw.strip():
        found.append(raw.strip())
    assumptions = data.get("assumptions")
    if isinstance(assumptions, dict):
        raw = assumptions.get("symbol")
        if isinstance(raw, str) and raw.strip():
            found.append(raw.strip())
    # 去重但保持顺序：同一标的在两层里都写了不算两个
    return list(dict.fromkeys(found))


def infer_manifest(code: str = "", params: dict[str, Any] | None = None) -> dict[str, Any]:
    """存量策略的默认契约：只依赖日线，窗口跟着慢线走。

    ``code`` 目前不参与推断（策略没有取数入口，只能消费注入的 K 线）；
    保留参数是为了以后从源码识别 ``self.datas`` 之外的需求时有落点。
    """
    slow = _slow_period(params)
    history = max(60, slow * 3) if slow else 60
    symbols = _symbols_from_params(params)
    return {
        "schemaVersion": MANIFEST_SCHEMA_VERSION,
        "required": [DEFAULT_CAPABILITY],
        "optional": [],
        "historyBars": history,
        "adjust": "none",
        "alignment": "close",
        "decisionTime": "close",
        "crossSection": False,
        "pointInTime": False,
        "universe": {"kind": "list", "symbols": symbols},
        "inferred": True,
    }


def _str_list(value: Any, *, field: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise ManifestError("MANIFEST_INVALID", f"{field} 必须是字符串数组", field=field)
    out: list[str] = []
    for item in value:
        cap = str(item or "").strip()
        if not cap:
            continue
        if cap not in CAPABILITY_BY_ID:
            raise ManifestError(
                "MANIFEST_INVALID",
                f"{field} 里有未知能力「{cap}」：能力必须是词表 ID（见 /api/data/capabilities）",
                field=field)
        if cap not in out:
            out.append(cap)
    return out


def normalize_manifest(raw: Any, *,
                       params: dict[str, Any] | None = None) -> dict[str, Any]:
    """把任意输入规范成存档契约；``None``/空字典 → 默认推断。

    严格只做「形状 + 词表 + 自洽」校验，不判断当前有没有来源。
    """
    if raw is None or raw == {}:
        return infer_manifest(params=params)
    if not isinstance(raw, dict):
        raise ManifestError("MANIFEST_INVALID", "数据契约必须是 JSON 对象")

    base = infer_manifest(params=params)
    required = _str_list(raw.get("required"), field="required")
    optional = _str_list(raw.get("optional"), field="optional")

    if not required:
        raise ManifestError(
            "MANIFEST_INVALID",
            "required 不能为空：策略至少要消费 bar.daily（否则运行时无数据可注入）",
            field="required")
    if DEFAULT_CAPABILITY not in required:
        raise ManifestError(
            "MANIFEST_INVALID",
            f"required 必须包含 {DEFAULT_CAPABILITY}：运行时要先有日线才能投递派生能力",
            field="required")
    overlap = sorted(set(required) & set(optional))
    if overlap:
        raise ManifestError(
            "MANIFEST_INVALID",
            f"同一能力不能同时是必需和可选：{', '.join(overlap)}",
            field="optional")

    adjust = str(raw.get("adjust") or base["adjust"]).strip().lower()
    if adjust not in _ADJUSTS:
        raise ManifestError(
            "MANIFEST_INVALID", f"adjust 只能是 {'/'.join(_ADJUSTS)}", field="adjust")
    alignment = str(raw.get("alignment") or base["alignment"]).strip().lower()
    if alignment not in _ALIGNMENTS:
        raise ManifestError(
            "MANIFEST_INVALID", f"alignment 只能是 {'/'.join(_ALIGNMENTS)}",
            field="alignment")
    decision_time = str(raw.get("decisionTime") or base["decisionTime"]).strip().lower()
    if decision_time not in _DECISION_TIMES:
        raise ManifestError(
            "MANIFEST_INVALID",
            f"decisionTime 只能是 {'/'.join(_DECISION_TIMES)}", field="decisionTime")

    universe_raw = raw.get("universe")
    if universe_raw is None:
        universe = dict(base["universe"])
    elif not isinstance(universe_raw, dict):
        raise ManifestError("MANIFEST_INVALID", "universe 必须是对象", field="universe")
    else:
        kind = str(universe_raw.get("kind") or "list").strip().lower()
        if kind not in _UNIVERSE_KINDS:
            raise ManifestError(
                "MANIFEST_INVALID", f"universe.kind 只能是 {'/'.join(_UNIVERSE_KINDS)}",
                field="universe.kind")
        symbols_raw = universe_raw.get("symbols") or []
        if not isinstance(symbols_raw, (list, tuple)):
            raise ManifestError(
                "MANIFEST_INVALID", "universe.symbols 必须是字符串数组",
                field="universe.symbols")
        symbols = [str(s).strip() for s in symbols_raw if str(s).strip()]
        if len(symbols) > _MAX_SYMBOLS:
            raise ManifestError(
                "MANIFEST_INVALID", f"universe.symbols 最多 {_MAX_SYMBOLS} 个",
                field="universe.symbols")
        universe = {"kind": kind, "symbols": list(dict.fromkeys(symbols))}
        if kind == "auto":
            universe["limit"] = _positive_int(
                universe_raw.get("limit"), default=50, minimum=1, maximum=500)
        elif kind == "sector":
            sector = str(universe_raw.get("sector") or "").strip().upper()
            if not (sector.startswith("BK") and sector[2:].isdigit()):
                raise ManifestError(
                    "MANIFEST_INVALID",
                    "universe.kind=sector 需要 universe.sector，形如 BK0896",
                    field="universe.sector")
            universe["sector"] = sector
            universe["limit"] = _positive_int(
                universe_raw.get("limit"), default=50, minimum=2, maximum=500)
            if "sector.member" not in required:
                raise ManifestError(
                    "MANIFEST_INVALID",
                    "universe.kind=sector 时 required 必须声明 sector.member"
                    "（否则板块成分不会被算作这个策略的数据依赖）",
                    field="required")

    cross_section = bool(raw.get("crossSection", base["crossSection"]))
    if cross_section and universe["kind"] not in ("list", "sector"):
        raise ManifestError(
            "MANIFEST_INVALID",
            "crossSection=true 需要 universe.kind=list 或 sector"
            "（横截面必须有明确标的池）",
            field="universe")
    if cross_section and universe["kind"] == "list" and "universe.cn" not in required:
        raise ManifestError(
            "MANIFEST_INVALID",
            "crossSection=true 时 required 必须声明 universe.cn",
            field="required")

    history = _positive_int(raw.get("historyBars"), default=base["historyBars"])
    return {
        "schemaVersion": _positive_int(
            raw.get("schemaVersion"), default=MANIFEST_SCHEMA_VERSION),
        "required": required,
        "optional": optional,
        "historyBars": history,
        "adjust": adjust,
        "alignment": alignment,
        "decisionTime": decision_time,
        "crossSection": cross_section,
        "pointInTime": bool(raw.get("pointInTime", base["pointInTime"])),
        "universe": universe,
        "inferred": False,
    }


def runtime_unsupported(manifest: dict[str, Any] | None, *,
                        mode: str = "live") -> list[str]:
    """运行时投递不了的能力（按模式区分），用于 fail-closed 跳过。

    回测与模拟/实盘都允许 ``universe.cn``：回测一次跑完整段历史，模拟/实盘
    每个 tick 重放历史后只执行最后一根 bar 的信号。
    """
    data = manifest or {}
    required = [str(c) for c in data.get("required") or []]
    allowed = (SIM_LIVE_RUNTIME_CAPABILITIES
               if str(mode or "").lower() in ("sim", "live")
               else BACKTEST_RUNTIME_CAPABILITIES)
    return [c for c in required if c not in allowed]
