"""交易通道协议规格（单一事实源）。

每个通道协议（fqgate / guling / qmt / paper）的能力声明、契约要求、
校验规则集中在此定义，供 PreGate / ContractGate / 前端 / Java 侧共享。

设计原则：
- 纯数据，无运行时依赖（除 dataclasses + re）
- 新增通道只加一个 ``TradeChannelSpec`` 实例，不改校验框架
- ``desktop_supported`` 控制桌面端可见性（桌面端只暴露 fqgate / guling）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class TradeChannelSpec:
    """通道协议规格（不可变，进程级单例）。

    定义一个交易通道协议的全部能力与契约要求，供三层校验框架使用：

    1. ``PreGate`` 按 ``pregate_class`` 探测通道可达性
    2. ``RiskGate``（共享）做单笔风控
    3. ``ContractGate`` 按 ``contractgate_rules`` 校验协议契约
    """

    code: str
    """通道标识：fqgate / guling / qmt / paper"""

    label: str
    """显示名"""

    desktop_supported: bool
    """桌面端是否可选。桌面端只暴露 ``desktop_supported=True`` 的通道。"""

    capabilities: frozenset[str]
    """
    能力声明（决定 ``ContractGate`` 的能力门控）：
    ``buy / sell / cancel / modify / batch / ticket / query_balance / query_position / query_orders``
    调用未声明能力 → ``not_supported``，不运行时炸 AttributeError。
    """

    market_codes: dict[str, str]
    """市场码映射：{沪: XSHG, 深: XSHE, 北: XBSE}。用于 ContractGate 校验。"""

    idempotency_key: str
    """幂等键字段名：clientRequestId / client_order_id"""

    idempotency_pattern: str
    """幂等键正则（用于 ContractGate 校验格式）"""

    price_type: str
    """price 字段类型：'string'（FQGate 要求 ASCII 十进制）/ 'float'"""

    amount_type: str
    """amount 字段类型：'string' / 'int'"""

    cancel_requires_security: bool
    """撤单是否必带 security{market,code}（FQGate 要求，guling 不要求）"""

    pregate_class: str
    """PreGate 实现类名（运行时按名查找）"""

    live_required_pregate_fields: tuple[str, ...]
    """放行实盘必须满足的 PreGate 字段（全部为 True 才 live_allowed）"""

    notes: str
    """通道当前状态说明（阻塞项、注意事项）"""


# ────────────────────────────────────────────────────────────────
# 通道规格实例（4 个）
# ────────────────────────────────────────────────────────────────

FQGATE_SPEC = TradeChannelSpec(
    code="fqgate",
    label="FQGate 插件交易",
    desktop_supported=True,
    capabilities=frozenset({
        "buy", "sell", "cancel", "modify", "batch", "ticket",
        "query_balance", "query_position", "query_orders",
    }),
    market_codes={"沪": "XSHG", "深": "XSHE", "北": "XBSE"},
    idempotency_key="clientRequestId",
    idempotency_pattern=r"^[\x20-\x7e]{8,128}$",
    price_type="string",
    amount_type="string",
    cancel_requires_security=True,
    pregate_class="FQGatePreGate",
    live_required_pregate_fields=("logged_in", "query_available"),
    notes=(
        "PreGate = /v2/trade/client/state 的 loggedIn + xiadan/query 可用；"
        "同花顺里没登录、或选中「模拟炒股」这类未登录账户时，查询返回 501 host_limited "
        "→ 强制 dry_run（即使 ALLOW_LIVE=1）。"
        "市场码 XBSE ≠ 行情侧 XBEI。price/amount 必须字符串。"
    ),
)

GULING_SPEC = TradeChannelSpec(
    code="guling",
    label="guling-trader 主通道",
    desktop_supported=True,
    capabilities=frozenset({
        "buy", "sell", "cancel", "query_balance", "query_position", "query_orders",
    }),
    market_codes={"沪": "USHA", "深": "USZA"},
    idempotency_key="client_order_id",
    idempotency_pattern=r"^gl-[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    price_type="float",
    amount_type="int",
    cancel_requires_security=False,
    pregate_class="GulingPreGate",
    live_required_pregate_fields=("hub_online",),
    notes=(
        "成熟可用。submitted_unconfirmed 禁止换 id 重发。"
        "改单/批量/ticket 不支持。默认 dry_run=True。"
    ),
)

QMT_SPEC = TradeChannelSpec(
    code="qmt",
    label="miniQMT / xtquant",
    desktop_supported=False,
    capabilities=frozenset({
        "buy", "sell", "cancel", "modify",
        "query_balance", "query_position", "query_orders",
    }),
    market_codes={"沪": "SH", "深": "SZ"},
    idempotency_key="client_order_id",
    idempotency_pattern=r"^[\w-]{8,64}$",
    price_type="float",
    amount_type="int",
    cancel_requires_security=False,
    pregate_class="QmtPreGate",
    live_required_pregate_fields=("connected",),
    notes="规划中，需券商开户验资 + xtquant 环境。尚未接入。",
)

PAPER_SPEC = TradeChannelSpec(
    code="paper",
    label="纸面模拟",
    desktop_supported=False,
    capabilities=frozenset({
        "buy", "sell", "cancel", "modify", "batch",
        "query_balance", "query_position", "query_orders",
    }),
    market_codes={"沪": "SH", "深": "SZ", "北": "BJ"},
    idempotency_key="client_order_id",
    idempotency_pattern=r"^paper-[\w-]{8,64}$",
    price_type="float",
    amount_type="int",
    cancel_requires_security=False,
    pregate_class="PaperPreGate",
    live_required_pregate_fields=(),
    notes="规划中，无柜台依赖，永远 dry_run。抽象试金石。",
)

# ────────────────────────────────────────────────────────────────
# 注册表
# ────────────────────────────────────────────────────────────────

ALL_SPECS: tuple[TradeChannelSpec, ...] = (FQGATE_SPEC, GULING_SPEC, QMT_SPEC, PAPER_SPEC)

_SPECS_BY_CODE: dict[str, TradeChannelSpec] = {s.code: s for s in ALL_SPECS}


def get_spec(code: str) -> TradeChannelSpec | None:
    """按 code 获取通道规格。"""
    return _SPECS_BY_CODE.get(code)


def desktop_specs() -> tuple[TradeChannelSpec, ...]:
    """桌面端可见的通道（desktop_supported=True）。"""
    return tuple(s for s in ALL_SPECS if s.desktop_supported)


def spec_to_dict(spec: TradeChannelSpec) -> dict:
    """规格序列化（供 API 返回 / 前端消费）。"""
    return {
        "code": spec.code,
        "label": spec.label,
        "desktop_supported": spec.desktop_supported,
        "capabilities": sorted(spec.capabilities),
        "market_codes": spec.market_codes,
        "idempotency_key": spec.idempotency_key,
        "idempotency_pattern": spec.idempotency_pattern,
        "price_type": spec.price_type,
        "amount_type": spec.amount_type,
        "cancel_requires_security": spec.cancel_requires_security,
        "pregate_class": spec.pregate_class,
        "live_required_pregate_fields": list(spec.live_required_pregate_fields),
        "notes": spec.notes,
    }
