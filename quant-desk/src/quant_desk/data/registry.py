"""Provider 注册与能力矩阵。

职责只有三件：

1. 声明“谁能提供什么能力”（Provider 是静态的，能力是词表里的 ID）；
2. 把探测结果落到 ``data_capability`` / ``data_probe_run``；
3. 生成界面要的能力矩阵（含 TTL 过期、Provider 优先级、规划中的来源）。

这里**不做**取数路由（Resolver 在 P1 之后才引入，见 KKQ-IMP-DATA-001 第 8 节），
也不主动发起探测——探测的副作用全部留在 ``data/probe.py``，方便单测注入假客户端。
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .catalog import CAPABILITIES, CAPABILITY_BY_ID
from .manifest import (
    BACKTEST_RUNTIME_CAPABILITIES,
    SIM_LIVE_RUNTIME_CAPABILITIES,
)
from .schema import ensure_data_tables

# 运行时投递模式：回测一次跑完整段历史，模拟/实盘每 tick 重放后只执行最新一根。
# 板块成分只在后两者开放，所以面板必须分模式回答「哪里能用」。
RUNTIME_MODES = ("backtest", "sim", "live")


def runtime_modes(capability: str) -> list[str]:
    """该能力在哪些运行时模式下会被真正投递（空列表＝能取数但策略用不了）。"""
    cap = str(capability or "")
    modes: list[str] = []
    if cap in BACKTEST_RUNTIME_CAPABILITIES:
        modes.append("backtest")
    if cap in SIM_LIVE_RUNTIME_CAPABILITIES:
        modes.extend(("sim", "live"))
    return [m for m in RUNTIME_MODES if m in modes]

__all__ = [
    "Provider", "PROVIDERS", "PROVIDER_BY_ID", "DataRegistry",
    "STATUS_OK", "STATUS_UNKNOWN", "STATUS_PLANNED", "STATUS_UNCONFIGURED",
    "STATUS_DISABLED", "STATUS_THROTTLED", "STATUS_LABELS", "PROBE_REUSE_SECS",
    "CAPABILITY_SCHEMA_VERSION", "effective_sources", "validate_providers",
]

# 能力契约增量版本：新增 source/asOf/unit/limits/probeStatus/degradedReason/deliverable。
CAPABILITY_SCHEMA_VERSION = "1.1"

STATUS_OK = "ok"
STATUS_DEGRADED = "degraded"
STATUS_ABSENT = "absent"
STATUS_AUTH = "auth"
STATUS_UNSUPPORTED = "unsupported"
STATUS_TIMEOUT = "timeout"
STATUS_THROTTLED = "throttled"
STATUS_EMPTY = "empty"
STATUS_ERROR = "error"
STATUS_UNKNOWN = "unknown"
# 以下三个不是探测结果，是矩阵渲染用的派生状态
STATUS_PLANNED = "planned"
STATUS_UNCONFIGURED = "unconfigured"
STATUS_DISABLED = "disabled"

STATUS_LABELS: dict[str, str] = {
    STATUS_OK: "可用",
    STATUS_DEGRADED: "不稳定",
    STATUS_ABSENT: "未安装/未启动",
    STATUS_AUTH: "未登录/已到期",
    STATUS_UNSUPPORTED: "该源不支持",
    STATUS_TIMEOUT: "超时",
    STATUS_THROTTLED: "限频/额度耗尽",
    STATUS_EMPTY: "无数据",
    STATUS_ERROR: "异常",
    STATUS_UNKNOWN: "未探测",
    STATUS_PLANNED: "规划中",
    STATUS_UNCONFIGURED: "无来源",
    STATUS_DISABLED: "已停用",
}

# 同一 Provider 的探测结果 10 秒内复用：两个页面同时打开不让网关吃两遍请求
PROBE_REUSE_SECS = 10.0
# 默认 TTL：成功 10 分钟；缺失/未授权 60 分钟（这两种不会自己好，别反复撞）；
# 超时/异常/空数据 5 分钟（网关卡一下、盘中空数据都可能自己恢复，不能锁一小时）。
TTL_OK_SECS = 600
TTL_BAD_SECS = 3600
TTL_TRANSIENT_SECS = 300

# 状态排序：越小越好，矩阵顶部汇总取「最好的那个源」
_STATUS_RANK = {
    STATUS_OK: 0,
    STATUS_DEGRADED: 1,
    STATUS_UNKNOWN: 2,
    STATUS_EMPTY: 3,
    STATUS_TIMEOUT: 4,
    STATUS_THROTTLED: 5,
    STATUS_UNSUPPORTED: 6,
    STATUS_ABSENT: 7,
    STATUS_AUTH: 8,
    STATUS_ERROR: 9,
    STATUS_PLANNED: 10,
    STATUS_UNCONFIGURED: 11,
    STATUS_DISABLED: 12,
}

# 规划中与已停用都不算「有效来源」，不参与能力整体状态的汇总
_NON_EFFECTIVE_STATUSES = frozenset({STATUS_PLANNED, STATUS_DISABLED})


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    kind: str                    # gateway | fallback | local | file | plugin
    description: str
    capabilities: tuple[str, ...]
    markets: tuple[str, ...] = ()
    planned: tuple[str, ...] = ()
    priority: dict[str, int] = field(default_factory=dict)
    requires: str = ""
    # 公共网页源才需要：来源条款/再分发限制。为空表示无额外合规说明。
    compliance: str = ""
    # 停用的来源仍留在注册表供展示，但不参与选源与汇总，避免「假多源」。
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "planned": list(self.planned),
            "markets": list(self.markets),
            "priority": dict(self.priority),
            "requires": self.requires,
            "compliance": self.compliance,
            "enabled": self.enabled,
        }


PROVIDERS: tuple[Provider, ...] = (
    Provider(
        id="kkdate", label="kkdate 本机行情网关", kind="gateway",
        description="本机行情取数服务（默认 127.0.0.1:8787），2.0.1 起唯一实时行情来源",
        capabilities=("bar.daily", "bar.minute", "quote.snapshot", "depth.l5",
                      "tick.trade", "intraday.1m", "corporate.action",
                      "calendar.trading", "universe.cn"),
        markets=("USHA", "USZA", "XBEI"),
        priority={"live": 10, "backtest": 20, "research": 10},
        requires="kkdate 服务",
    ),
    Provider(
        id="trader_fallback", label="受控端行情兜底（2.0.1 起停用）", kind="fallback",
        description="历史兜底路径；2.0.1 起行情只走 kkdate，不再静默回退",
        capabilities=("quote.snapshot", "bar.daily"),
        markets=("USHA", "USZA"),
        priority={"live": 999, "backtest": 999, "research": 999},
        requires="已停用",
        enabled=False,
    ),
    Provider(
        id="local_store", label="本地数据仓", kind="local",
        description="回测优先：已落库的日线/分钟线/复权因子/派生画像，断网也能复现",
        capabilities=("bar.daily", "limit.pool", "profile.security",
                      "adj.factor", "universe.cn"),
        planned=("bar.minute",),
        priority={"live": 0, "backtest": 5, "research": 5},
        requires="P3b：日线 + 涨停池/证券画像派生 + 复权因子（文件导入除权除息后派生）",
    ),
    Provider(
        id="file_import", label="本地文件导入", kind="file",
        description="CSV/Parquet 导入财务、板块成分等网关没有的数据",
        capabilities=(),
        planned=("fundamental.report", "sector.member"),
        priority={"live": 50, "backtest": 10, "research": 20},
        requires="P2 落地",
    ),
    Provider(
        id="public_research", label="公共研究源（公开网页接口）", kind="public",
        description=("财务报表 / 一致预期 / 公告 / 估值历史（按标的）+ 行业板块成分"
                     "（按板块）+ 涨跌分布与成交额榜（按市场），按需抓取；公开接口，"
                     "不保证 SLA，字段随来源改版可能变化"),
        capabilities=("fundamental.report", "estimate.consensus",
                      "valuation.history", "news.announcement", "sector.member",
                      "market.breadth", "market.turnover"),
        markets=("USHA", "USZA", "XBEI"),
        priority={"live": 900, "backtest": 900, "research": 30},
        requires="设置 → 数据能力 → 公共研究源（默认关闭）",
        compliance=("来源为公开网页接口，条款与再分发许可未逐条审核："
                    "仅限本机自用，不得把抓取结果作为数据产品对外分发"),
    ),
    Provider(
        id="kkdate_research", label="kkdate 研究数据（扶摇）", kind="gateway",
        description=("经 kkdate 网关读取的扶摇商业数据：估值快照、同花顺指数与成分、"
                     "财务报表/指标。kkquant 不保存、不直连、不回显 Fuyao API Key；"
                     "只有 kkdate 已注册对应 provider 时才显示可用"),
        capabilities=("valuation.history", "sector.member", "fundamental.report"),
        markets=("USHA", "USZA", "XBEI"),
        priority={"live": 800, "backtest": 800, "research": 25},
        requires="kkdate 服务 + 对应扶摇 provider 已启用",
        compliance="商业授权数据，仅在 kkdate 服务端/采集环境配置凭据；本机自用，不对外分发",
    ),
)

PROVIDER_BY_ID: dict[str, Provider] = {p.id: p for p in PROVIDERS}
# 读侧兼容别名：历史落库的 "fqgate" 仍解析到 kkdate Provider
PROVIDER_BY_ID["fqgate"] = PROVIDER_BY_ID["kkdate"]

_PROVIDER_ALIASES = {"fqgate": "kkdate"}


def _canonical_provider(provider_id: str) -> str:
    """把历史 provider 键归一到当前键（读侧兼容，不破坏存量行）。"""
    key = str(provider_id or "").strip()
    return _PROVIDER_ALIASES.get(key, key)


def effective_sources(capability_id: str) -> tuple[Provider, ...]:
    """实际可参与选源的 Provider：必须启用，且在 capabilities 里真声明了该能力。

    停用的来源（如 trader_fallback）即使还挂在 capabilities 上也不算数——
    这是把「名义多源」戳破的唯一口径，矩阵与契约校验共用它。
    """
    return tuple(p for p in PROVIDERS
                 if p.enabled and capability_id in p.capabilities)


def validate_providers(providers: Iterable[Provider] = PROVIDERS) -> list[str]:
    """最小 Provider 契约校验，返回问题描述（空列表＝全部合规）。

    只查两件会骗人的事：声明的能力 ID 必须在 ``CAPABILITIES`` 词表中；
    已停用的来源不得出现在任何能力的实际选源结果里。不引入注册表之外的抽象。
    """
    known = set(CAPABILITY_BY_ID)
    problems: list[str] = []
    valid = tuple(providers)
    for p in valid:
        for cap_id in (*p.capabilities, *p.planned):
            if cap_id not in known:
                problems.append(f"{p.id}: 能力 ID {cap_id} 不在词表中")
    for p in valid:
        if p.enabled:
            continue
        for cap_id in p.capabilities:
            if p in effective_sources(cap_id):
                problems.append(f"停用来源 {p.id} 仍参与 {cap_id} 选源")
    return problems


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _age_secs(stamp: str | None, now: datetime | None = None) -> float | None:
    if not stamp:
        return None
    try:
        parsed = datetime.fromisoformat(str(stamp))
    except ValueError:
        return None
    now = now or datetime.now()
    return max(0.0, (now - parsed).total_seconds())


_UNITS: dict[str, Any] = {
    "bar.daily": {"price": "CNY", "volume": "shares", "amount": "CNY"},
    "quote.snapshot": {"price": "CNY", "volume": "shares", "amount": "CNY"},
    "bar.minute": {"price": "CNY", "volume": "shares", "amount": "CNY"},
    "depth.l5": {"price": "CNY", "volume": "shares"},
    "tick.trade": {"price": "CNY", "volume": "shares"},
    "intraday.1m": {"price": "CNY", "avg_price": "CNY", "volume": "shares"},
    "valuation.history": {"pe_ttm": "ratio", "pe_lyr": "ratio", "pb": "ratio",
                          "ps": "ratio", "close": "CNY", "market_cap": "CNY"},
    "fundamental.report": {"revenue": "CNY", "net_profit": "CNY",
                           "roe": "ratio", "debt_ratio": "ratio",
                           "eps": "CNY/share"},
    "sector.member": {"weight": "ratio"},
    "market.breadth": {"up": "count", "down": "count", "flat": "count",
                       "limit_up": "count", "limit_down": "count"},
    "market.turnover": {"price": "CNY", "change_pct": "percent",
                        "amount": "CNY", "turnover_rate": "ratio"},
    "lhb.detail": {"buy": "CNY", "sell": "CNY"},
}


def _capability_units(capability_id: str) -> dict[str, str]:
    raw = _UNITS.get(capability_id) or {}
    return dict(raw) if isinstance(raw, dict) else {}


def _primary_source(effective: tuple[Provider, ...],
                    cells: list[dict[str, Any]], overall: str) -> Provider | None:
    by_id = {p.id: p for p in effective}
    for cell in cells:
        if cell.get("status") == overall and cell.get("id") in by_id:
            return by_id[cell["id"]]
    return effective[0] if effective else None


def _degraded_reason(overall: str, cells: list[dict[str, Any]]) -> str:
    if overall in (STATUS_OK, STATUS_UNKNOWN, STATUS_PLANNED,
                   STATUS_UNCONFIGURED, STATUS_DISABLED):
        return ""
    for cell in cells:
        if cell.get("status") != overall:
            continue
        text = str(cell.get("errorMessage") or cell.get("detail") or "")
        if text:
            return text[:300]
    return ""


class DataRegistry:
    """能力矩阵仓储。连接与 ``StrategyStore`` 同一套约定：复用主库、单连接。

    ``public_sources`` 是公共研究源的运行期开关（设置页可改）：关闭时该 Provider
    在矩阵里显示「无来源」，而不是「未探测」——否则用户会以为点一次探测就能好。
    """

    def __init__(self, db_path: Path, store: Any = None, *,
                 public_sources: bool = False) -> None:
        self.db_path = db_path
        self.store = store  # DataStore 可选注入：本地仓状态由真实覆盖决定
        self.public_sources = bool(public_sources)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        ensure_data_tables(self._conn)

    def close(self) -> None:
        self._conn.close()

    # --- 写入 ---------------------------------------------------------------

    def save_results(self, provider_id: str, results: Iterable[Any],
                     *, started_at: str | None = None,
                     finished_at: str | None = None) -> dict[str, Any]:
        """把一次探测的结果落库，并记一条 ``data_probe_run``。

        ``results`` 元素只需有 ``case/capability/status/latency_ms/error_class/
        error_msg`` 属性（``probe.ProbeResult``）；这里不 import probe，避免环。
        """
        provider_id = _canonical_provider(provider_id)
        started_at = started_at or _now()
        finished_at = finished_at or _now()
        items = list(results)
        ok = sum(1 for r in items if getattr(r, "status", "") == STATUS_OK)
        failed = sum(1 for r in items
                     if getattr(r, "status", "") not in (STATUS_OK, STATUS_UNKNOWN))
        provider = PROVIDER_BY_ID.get(provider_id)
        coverage = json.dumps({"markets": list(provider.markets) if provider else []},
                              ensure_ascii=False)
        for r in items:
            cap_id = getattr(r, "capability", None)
            if not cap_id:
                continue
            cap = CAPABILITY_BY_ID.get(cap_id)
            if cap is None:
                continue
            status = str(getattr(r, "status", STATUS_ERROR))
            if status in (STATUS_OK, STATUS_DEGRADED):
                ttl = TTL_OK_SECS
            elif status in (STATUS_ABSENT, STATUS_AUTH, STATUS_UNSUPPORTED):
                ttl = TTL_BAD_SECS
            else:
                ttl = TTL_TRANSIENT_SECS
            row = self._conn.execute(
                "SELECT last_ok_at FROM data_capability "
                "WHERE capability_id=? AND provider_id=?",
                (cap_id, provider_id)).fetchone()
            last_ok = row["last_ok_at"] if row else None
            if status in (STATUS_OK, STATUS_DEGRADED):
                last_ok = finished_at
            self._conn.execute(
                """
                INSERT INTO data_capability
                    (capability_id, provider_id, contract_ver, status,
                     coverage_json, latency_ms, last_ok_at, last_probe_at,
                     error_class, error_msg, ttl_secs)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(capability_id, provider_id) DO UPDATE SET
                    contract_ver=excluded.contract_ver,
                    status=excluded.status,
                    coverage_json=excluded.coverage_json,
                    latency_ms=excluded.latency_ms,
                    last_ok_at=excluded.last_ok_at,
                    last_probe_at=excluded.last_probe_at,
                    error_class=excluded.error_class,
                    error_msg=excluded.error_msg,
                    ttl_secs=excluded.ttl_secs
                """,
                (cap_id, provider_id, 1, status, coverage,
                 int(getattr(r, "latency_ms", 0) or 0), last_ok, finished_at,
                 str(getattr(r, "error_class", "") or ""),
                 str(getattr(r, "error_msg", "") or "")[:500], ttl))

        run_id = f"probe-{uuid.uuid4().hex[:10]}"
        detail = [r.as_dict() if hasattr(r, "as_dict") else dict(r) for r in items]
        self._conn.execute(
            "INSERT INTO data_probe_run "
            "(id, started_at, finished_at, provider_id, total, ok, failed, detail_json) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (run_id, started_at, finished_at, provider_id, len(items), ok, failed,
             json.dumps(detail, ensure_ascii=False)))
        self._conn.commit()
        return {
            "id": run_id,
            "providerId": provider_id,
            "startedAt": started_at,
            "finishedAt": finished_at,
            "total": len(items),
            "ok": ok,
            "failed": failed,
            "results": detail,
            "reused": False,
        }

    # --- 读取 ---------------------------------------------------------------

    def _rows(self) -> dict[tuple[str, str], sqlite3.Row]:
        rows = self._conn.execute("SELECT * FROM data_capability").fetchall()
        return {(str(r["capability_id"]), _canonical_provider(r["provider_id"])): r
                for r in rows}

    def matrix(self) -> list[dict[str, Any]]:
        """能力 × Provider 的完整矩阵（含过期转 unknown、规划中、无来源）。"""
        rows = self._rows()
        now = datetime.now()
        out: list[dict[str, Any]] = []
        for cap in CAPABILITIES:
            providers = [p for p in PROVIDERS
                         if cap.id in p.capabilities or cap.id in p.planned]
            cells: list[dict[str, Any]] = []
            for p in providers:
                if not p.enabled:
                    # 停用来源仍要露出，但标「已停用」而非「未探测/可用」：
                    # 失败必须显性，用户不能误以为还能切过去。
                    cells.append({
                        "id": p.id, "label": p.label,
                        "status": STATUS_DISABLED,
                        "statusLabel": STATUS_LABELS[STATUS_DISABLED],
                        "stale": False, "lastProbeAt": None, "lastOkAt": None,
                        "latencyMs": None, "errorClass": "", "errorMessage": "",
                        "detail": (f"该来源已停用：{p.requires or '不再支持'}；"
                                   "不作为可用来源，也不会被选源"),
                    })
                    continue
                declared = cap.id in p.capabilities
                row = rows.get((cap.id, p.id))
                if declared and p.id == "public_research" and not self.public_sources:
                    # 默认关闭不是故障：给一句能照做的说明，别让用户反复点探测
                    cells.append({
                        "id": p.id, "label": p.label,
                        "status": STATUS_UNCONFIGURED,
                        "statusLabel": STATUS_LABELS[STATUS_UNCONFIGURED],
                        "stale": False, "lastProbeAt": None, "lastOkAt": None,
                        "latencyMs": None, "errorClass": "", "errorMessage": "",
                        "detail": ("公共研究源默认关闭：到「设置 → 数据能力」开启，"
                                   "并确认来源使用限制（仅本机自用，不得再分发）"),
                        "compliance": p.compliance,
                    })
                    continue
                if declared and p.id == "kkdate_research" and row is None:
                    # 未探测前不能假装可用：等 kkdate 能力清单确认对应 provider 已注册。
                    cells.append({
                        "id": p.id, "label": p.label,
                        "status": STATUS_UNCONFIGURED,
                        "statusLabel": STATUS_LABELS[STATUS_UNCONFIGURED],
                        "stale": False, "lastProbeAt": None, "lastOkAt": None,
                        "latencyMs": None, "errorClass": "", "errorMessage": "",
                        "detail": ("尚未确认 kkdate 研究数据源：需 kkdate 启用对应扶摇 provider，"
                                   "并点击「重新探测」"),
                    })
                    continue
                if not declared:
                    cells.append({
                        "id": p.id, "label": p.label, "status": STATUS_PLANNED,
                        "statusLabel": STATUS_LABELS[STATUS_PLANNED],
                        "stale": False, "lastProbeAt": None, "lastOkAt": None,
                        "latencyMs": None, "errorClass": "", "errorMessage": "",
                        "detail": "该来源尚未接入，仅占位",
                    })
                    continue
                status = STATUS_UNKNOWN
                stale = False
                last_probe = None
                last_ok = None
                latency = None
                err_class = ""
                err_msg = ""
                local_detail = ""
                if p.id == "local_store" and self.store is not None:
                    if cap.id == "bar.daily":
                        info = self.store.summary(adjust=None)
                        if int(info.get("symbols") or 0) > 0:
                            status = STATUS_OK
                            last_ok = info.get("lastIngested")
                            local_detail = (f"已缓存 {info['symbols']} 个标的、"
                                            f"{info['bars']} 根日线")
                            cells.append({
                                "id": p.id, "label": p.label, "status": status,
                                "statusLabel": STATUS_LABELS.get(status, status),
                                "lastStatus": status, "stale": False,
                                "lastProbeAt": last_ok, "lastOkAt": last_ok,
                                "latencyMs": None, "errorClass": "",
                                "errorMessage": "", "detail": local_detail,
                                "coverage": info,
                            })
                            continue
                        local_detail = "尚未缓存任何日线，回测仍走网关"
                    elif cap.id in ("limit.pool", "profile.security"):
                        info = self.store.derived_summary(cap.id)
                        count = int(info.get("rows") or 0)
                        if count > 0:
                            status = STATUS_OK
                            last_ok = info.get("createdAt")
                            local_detail = (
                                f"已派生 {info.get('symbols', 0)} 个标的、"
                                f"{count} 行，规则 "
                                f"{info.get('ruleVersion') or '未知'}")
                            cells.append({
                                "id": p.id, "label": p.label, "status": status,
                                "statusLabel": STATUS_LABELS.get(status, status),
                                "lastStatus": status, "stale": False,
                                "lastProbeAt": last_ok, "lastOkAt": last_ok,
                                "latencyMs": None, "errorClass": "",
                                "errorMessage": "", "detail": local_detail,
                                "coverage": info,
                            })
                            continue
                        status = STATUS_EMPTY
                        local_detail = "本地尚无派生结果，请到设置页生成"
                        cells.append({
                            "id": p.id, "label": p.label, "status": status,
                            "statusLabel": STATUS_LABELS.get(status, status),
                            "lastStatus": status, "stale": False,
                            "lastProbeAt": None, "lastOkAt": None,
                            "latencyMs": None, "errorClass": "",
                            "errorMessage": "", "detail": local_detail,
                            "coverage": info,
                        })
                        continue
                    elif cap.id == "universe.cn":
                        coverage = [c for c in self.store.coverage(adjust=None)
                                    if int(c.get("bars") or 0) >= 2]
                        symbols = len({str(c.get("symbol")) for c in coverage})
                        # 横截面至少要两个标的，单一标的不能点亮「目录」。
                        if symbols >= 2:
                            status = STATUS_OK
                            local_detail = (f"本地目录 {symbols} 个标的；"
                                            "横截面回测可直接展开为多标的 data feed")
                        else:
                            status = STATUS_EMPTY
                            local_detail = ("本地不足 2 个标的的日线："
                                            "先同步至少两只股票再跑横截面")
                        cells.append({
                            "id": p.id, "label": p.label, "status": status,
                            "statusLabel": STATUS_LABELS.get(status, status),
                            "lastStatus": status, "stale": False,
                            "lastProbeAt": None, "lastOkAt": None,
                            "latencyMs": None, "errorClass": "",
                            "errorMessage": "", "detail": local_detail,
                            "coverage": {"symbols": symbols},
                        })
                        continue
                    elif cap.id == "adj.factor":
                        info = self.store.adj_factor_summary()
                        count = int(info.get("rows") or 0)
                        if count > 0:
                            status = STATUS_OK
                            local_detail = (f"已存 {info.get('symbols', 0)} 个标的、"
                                            f"{count} 条因子（{info.get('startDate') or '?'}"
                                            f" ~ {info.get('endDate') or '?'}）")
                        else:
                            status = STATUS_EMPTY
                            local_detail = ("本地尚无复权因子：先导入除权除息文件，"
                                            "再到设置页派生 adj.factor")
                        cells.append({
                            "id": p.id, "label": p.label, "status": status,
                            "statusLabel": STATUS_LABELS.get(status, status),
                            "lastStatus": status, "stale": False,
                            "lastProbeAt": None, "lastOkAt": None,
                            "latencyMs": None, "errorClass": "",
                            "errorMessage": "", "detail": local_detail,
                            "coverage": info,
                        })
                        continue
                if row is not None:
                    status = str(row["status"])
                    last_probe = row["last_probe_at"]
                    last_ok = row["last_ok_at"]
                    latency = row["latency_ms"]
                    err_class = str(row["error_class"] or "")
                    err_msg = str(row["error_msg"] or "")
                    age = _age_secs(last_probe, now)
                    ttl = int(row["ttl_secs"] or TTL_OK_SECS)
                    if age is not None and age > ttl:
                        # TTL 过期不删行：保留 last_ok_at 供排查，状态回到未探测
                        stale = True
                        status = STATUS_UNKNOWN
                cells.append({
                    "id": p.id, "label": p.label,
                    "status": status,
                    "statusLabel": STATUS_LABELS.get(status, status),
                    "lastStatus": str(row["status"]) if row is not None else None,
                    "stale": stale,
                    "lastProbeAt": last_probe,
                    "lastOkAt": last_ok,
                    "latencyMs": latency,
                    "errorClass": err_class,
                    "errorMessage": err_msg,
                    "detail": local_detail,
                    **({"compliance": p.compliance} if p.compliance else {}),
                })

            # 停用/规划中的单元格不是「可用来源」，不参与整体状态汇总：
            # 既不能拖累整体，也不能把未探测伪装成可用。
            scoring = [c["status"] for c in cells
                       if c["status"] not in _NON_EFFECTIVE_STATUSES]
            if scoring:
                overall = min(scoring, key=lambda s: _STATUS_RANK.get(s, 99))
            elif any(c["status"] == STATUS_DISABLED for c in cells):
                overall = STATUS_DISABLED
            elif cells:
                overall = STATUS_PLANNED
            else:
                overall = STATUS_UNCONFIGURED
            effective = effective_sources(cap.id)
            primary = _primary_source(effective, cells, overall)
            item = cap.to_dict()
            modes = runtime_modes(cap.id)
            item.update({
                "status": overall,
                "statusLabel": STATUS_LABELS.get(overall, overall),
                "providers": cells,
                # 实际可参与选源的来源：停用来源不算数，戳破「名义多源」。
                "effectiveSources": [p.id for p in effective],
                "effectiveSourceCount": len(effective),
                # 「能取数」和「策略能用」是两件事：后者只由运行时投递白名单决定。
                # 放在这里是为了让面板能直接标出来，而不是让用户点开策略才发现
                # 被 gate 拦下。三种模式分开给：板块成分只进模拟/实盘（回测拿它
                # 就是拿今天的名单穿越），面板要能说清「哪能用、哪不能用」。
                "runtimeModes": modes,
                "runtimeDelivered": bool(modes),
                # 增量契约字段（向后兼容）：来源、截至时间、单位、限制、探测/降级原因与可投递性。
                "schemaVersion": CAPABILITY_SCHEMA_VERSION,
                "source": (primary.id if primary else ""),
                "sourceLabel": (primary.label if primary else ""),
                "asOf": max((str(c.get("lastOkAt") or "") for c in cells), default="") or "",
                "unit": _capability_units(cap.id),
                "limits": {
                    "historyDepthDays": cap.history_depth_days,
                    "frequency": cap.frequency,
                    "adjustSupported": list(cap.adjust_supported),
                    "latencyClass": cap.latency_class,
                },
                "probeStatus": overall,
                "degradedReason": _degraded_reason(overall, cells),
                "deliverable": bool(modes),
            })
            out.append(item)
        return out

    def summary(self) -> dict[str, int]:
        """面向界面的一句话汇总。

        ``missing`` 仍是「所有非 ok 项」的总数（保持旧口径），但额外拆成
        ``error`` / ``unsupported`` / ``empty`` / ``unavailable``：让界面能说清
        「真故障」「该源不支持」「待生成」「网关未就绪」，而不是把八项一律红标。
        """
        counts = {"total": 0, "ok": 0, "degraded": 0, "missing": 0,
                  "planned": 0, "error": 0, "unsupported": 0, "empty": 0,
                  "unavailable": 0, "throttled": 0, "unknown": 0}
        for item in self.matrix():
            if item["planned"]:
                counts["planned"] += 1
                continue
            counts["total"] += 1
            status = item["status"]
            if status == STATUS_OK:
                counts["ok"] += 1
            elif status == STATUS_DEGRADED:
                counts["degraded"] += 1
            else:
                counts["missing"] += 1
                if status == STATUS_UNSUPPORTED:
                    counts["unsupported"] += 1
                elif status == STATUS_EMPTY:
                    counts["empty"] += 1
                elif status in (STATUS_ABSENT, STATUS_AUTH):
                    counts["unavailable"] += 1
                elif status == STATUS_THROTTLED:
                    counts["throttled"] += 1
                else:
                    # timeout / unknown 只是「没探出结论」，只有 error 才是真故障
                    bucket = "error" if status == STATUS_ERROR else "unknown"
                    counts[bucket] = counts.get(bucket, 0) + 1
        return counts

    def providers_snapshot(self) -> list[dict[str, Any]]:
        last = self._last_runs()
        out: list[dict[str, Any]] = []
        for p in PROVIDERS:
            item = p.to_dict()
            run = last.get(p.id)
            item["lastRun"] = {
                "id": run["id"], "finishedAt": run["finished_at"],
                "total": run["total"], "ok": run["ok"], "failed": run["failed"],
            } if run else None
            out.append(item)
        return out

    def _last_runs(self) -> dict[str, sqlite3.Row]:
        rows = self._conn.execute(
            "SELECT r.* FROM data_probe_run r "
            "JOIN (SELECT provider_id, MAX(finished_at) AS ts FROM data_probe_run "
            "      GROUP BY provider_id) m "
            "  ON r.provider_id=m.provider_id AND r.finished_at=m.ts"
        ).fetchall()
        return {_canonical_provider(r["provider_id"]): r for r in rows}

    def recent_run(self, provider_id: str,
                   within_secs: float = PROBE_REUSE_SECS) -> dict[str, Any] | None:
        """10 秒内刚探过就复用，避免两个页面同时打开重复打网关。"""
        provider_id = _canonical_provider(provider_id)
        row = self._conn.execute(
            "SELECT * FROM data_probe_run WHERE provider_id=? "
            "ORDER BY finished_at DESC LIMIT 1",
            (provider_id,)).fetchone()
        if row is None:
            return None
        age = _age_secs(row["finished_at"])
        if age is None or age > within_secs:
            return None
        try:
            detail = json.loads(row["detail_json"] or "[]")
        except ValueError:
            detail = []
        return {
            "id": row["id"],
            "providerId": _canonical_provider(row["provider_id"]),
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
            "total": int(row["total"]),
            "ok": int(row["ok"]),
            "failed": int(row["failed"]),
            "results": detail,
            "reused": True,
        }

    def run_history(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 100))
        rows = self._conn.execute(
            "SELECT id, started_at, finished_at, provider_id, total, ok, failed "
            "FROM data_probe_run ORDER BY finished_at DESC LIMIT ?",
            (limit,)).fetchall()
        return [{
            "id": r["id"], "startedAt": r["started_at"],
            "finishedAt": r["finished_at"], "providerId": _canonical_provider(r["provider_id"]),
            "total": r["total"], "ok": r["ok"], "failed": r["failed"],
        } for r in rows]
