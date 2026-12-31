"""交易通道协议规格（单一事实源）。

每个通道协议（当前仅 kktrade）的能力声明、契约要求、
校验规则集中在此定义，供 PreGate / ContractGate / 前端 / Java 侧共享。

设计原则：
- 纯数据，无运行时依赖（除 dataclasses + re）
- 新增通道只加一个 ``TradeChannelSpec`` 实例，不改校验框架
- ``desktop_supported`` 控制桌面端可见性（桌面端只暴露 ``desktop_supported=True`` 的通道，当前仅 kktrade）
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TradeChannelSpec:
    """通道协议规格（不可变，进程级单例）。

    定义一个交易通道协议的全部能力与契约要求，供三层校验框架使用：

    1. ``PreGate`` 按 ``pregate_class`` 探测通道可达性
    2. ``RiskGate``（共享）做单笔风控
    3. ``ContractGate`` 按 ``contractgate_rules`` 校验协议契约
    """

    code: str
    """通道标识：kktrade"""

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
    """price 字段类型：'string'（kktrade 要求 ASCII 十进制）"""

    amount_type: str
    """amount 字段类型：'string' / 'int'"""

    cancel_requires_security: bool
    """撤单是否必带 security{market,code}（撤单是否必须带 security{market,code}）"""

    pregate_class: str
    """PreGate 实现类名（运行时按名查找）"""

    live_required_pregate_fields: tuple[str, ...]
    """放行实盘必须满足的 PreGate 字段（全部为 True 才 live_allowed）"""

    notes: str
    """通道当前状态说明（阻塞项、注意事项）"""


# ────────────────────────────────────────────────────────────────
# 通道规格实例（仅 kktrade）
# ────────────────────────────────────────────────────────────────

KKTRADE_SPEC = TradeChannelSpec(
    # 下单统一走 kktrade 本机交易网关；历史 ``fqgate`` 通道键由调用侧兼容读取。
    code="kktrade",
    label="KKTrade 本机交易网关",
    desktop_supported=True,
    capabilities=frozenset({
        "buy", "sell", "cancel",
        "query_balance", "query_position", "query_orders",
    }),
    market_codes={"沪": "XSHG", "深": "XSHE", "北": "XBEI"},
    idempotency_key="client_order_id",
    idempotency_pattern=r"^[\x20-\x7e]{8,128}$",
    price_type="string",
    amount_type="int",
    cancel_requires_security=False,
    pregate_class="KKTradePreGate",
    live_required_pregate_fields=(
        "gateway_reachable", "channel_healthy", "account_ready", "live_ready",
    ),
    notes=(
        "2.0.1 起实盘统一走 kktrade 本机网关（默认 127.0.0.1:17800）。"
        "PreGate 同时校验网关存活、通道健康、已选账户、kktrade 自身 allow_live；"
        "任何一项不满足都强制 dry_run。改单/批量/ticket 暂不支持；"
        "写单超时返回 submitted_unconfirmed，禁止换 id 重发。"
    ),
)

# ────────────────────────────────────────────────────────────────
# 注册表
# ────────────────────────────────────────────────────────────────

ALL_SPECS: tuple[TradeChannelSpec, ...] = (KKTRADE_SPEC,)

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
