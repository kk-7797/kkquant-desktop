"""下单来源闸门（W2-5）。

规则只有一条，但必须 100% 生效：**没有 ``advice_id`` 的下单请求一律拒绝**。

为什么卡在这里而不是卡在界面上：界面上藏掉按钮只能防手滑，直连 ``/api/order`` 的
脚本、Agent、别的客户端照样能下单。个人客户端卖的是"每笔单子都能追溯到一条你看过的建议"，
这条链一断，回执、复盘、信任等级全都失去意义。
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Any

__all__ = [
    "GateDecision",
    "check_order_source",
    "check_channel_order_access",
    "audit_actor",
]

# 拒绝原因码：前端与审计都用它，不靠文案判断
CODE_ADVICE_REQUIRED = "advice_id_required"
CODE_ADVICE_UNKNOWN = "advice_not_found"
CODE_ADVICE_STATE = "advice_not_accepted"
CODE_SYMBOL_MISMATCH = "advice_symbol_mismatch"
CODE_SIDE_MISMATCH = "advice_side_mismatch"

# 程序化下单（Java 自动信号）准入码
CODE_CHANNEL_DISABLED = "channel_order_disabled"
CODE_CHANNEL_UNAUTHORIZED = "channel_token_invalid"
CODE_CHANNEL_UNSUPPORTED = "channel_order_unsupported"

# 允许程序化下单的通道白名单：Phase D 只开 fqgate（限价单）。
# 加通道必须同时在该通道实现「限价价量校验」，不能靠调用方自律。
CHANNEL_ORDER_CHANNELS = frozenset({"kktrade"})


@dataclass
class GateDecision:
    ok: bool
    status: int = 200
    code: str = ""
    message: str = ""
    audit_action: str = "order_blocked"

    def to_detail(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


def audit_actor(owner_scope: str | None, owner_id: str | None) -> str:
    """审计里的 actor：``GUEST:xxx`` / ``PERSON:xxx``。

    游客没有 id 时用 ``local``，意思是"本机、未登录"——不编一个假用户。
    """
    scope = (owner_scope or "GUEST").upper()
    ident = (owner_id or "").strip() or "local"
    return f"{scope}:{ident}"


def _bare(code: str) -> str:
    """把 ``USHA.600000`` 与 ``600000`` 归一到同一个代码；带市场前缀不影响比对。"""
    return str(code or "").strip().upper().split(".")[-1]


def check_order_source(*, advice_id: str | None, side: str, stock_no: str,
                       advice: Any | None) -> GateDecision:
    """判断这一单能不能下。

    ``advice`` 由调用方按 ``advice_id`` 查好后传入；查不到传 None。
    """
    if not (advice_id or "").strip():
        return GateDecision(
            False, 400, CODE_ADVICE_REQUIRED,
            "下单必须带 advice_id：每笔单子都要能追溯到一条已确认的建议",
            "order_blocked_no_advice")

    if advice is None:
        return GateDecision(
            False, 404, CODE_ADVICE_UNKNOWN,
            f"建议 {(advice_id or '').strip()} 不存在",
            "order_blocked_unknown_advice")

    status = str(getattr(advice, "status", "") or "")
    if status != "accepted":
        return GateDecision(
            False, 409, CODE_ADVICE_STATE,
            f"建议当前状态为 {status}，只有 accepted 的建议可以下单",
            "order_blocked_wrong_state")

    if _bare(getattr(advice, "symbol", "")) != _bare(stock_no):
        return GateDecision(
            False, 409, CODE_SYMBOL_MISMATCH,
            f"下单标的 {stock_no} 与建议标的 {getattr(advice, 'symbol', '')} 不一致",
            "order_blocked_symbol_mismatch")

    if str(getattr(advice, "side", "")) != str(side):
        return GateDecision(
            False, 409, CODE_SIDE_MISMATCH,
            f"下单方向 {side} 与建议方向 {getattr(advice, 'side', '')} 不一致",
            "order_blocked_side_mismatch")

    return GateDecision(True, 200, "", "", "order_placed")


def check_channel_order_access(*, expected_token: str | None, provided_token: str | None,
                               channel: str, order_type: str, price: Any) -> GateDecision:
    """程序化下单（Java 自动信号）准入判定。

    与 :func:`check_order_source` 的区别：自动信号没有 advice 记录，因此不要求
    ``advice_id``，改用 ``X-Channel-Token`` 共享令牌鉴权；但闸门不能少——
    令牌未配置时一律拒绝（fail-closed），通道只开白名单，且只允许限价单带价。

    ``expected_token`` 为空表示"程序化下单未启用"，返回 503 而不是放通。
    """
    expect = (expected_token or "").strip()
    if not expect:
        return GateDecision(
            False, 503, CODE_CHANNEL_DISABLED,
            "程序化下单未启用：未设置 QD_CHANNEL_TOKEN", "channel_order_blocked_disabled")

    got = (provided_token or "").strip()
    if not got or not hmac.compare_digest(got, expect):
        return GateDecision(
            False, 403, CODE_CHANNEL_UNAUTHORIZED,
            "通道令牌无效", "channel_order_blocked_unauthorized")

    code = (channel or "").strip().lower()
    if code not in CHANNEL_ORDER_CHANNELS:
        return GateDecision(
            False, 400, CODE_CHANNEL_UNSUPPORTED,
            f"程序化下单暂不支持通道 {code or '(空)'}，当前仅支持 {sorted(CHANNEL_ORDER_CHANNELS)}",
            "channel_order_blocked_unsupported")

    otype = (order_type or "").strip().upper()
    if otype not in ("LIMIT",):
        return GateDecision(
            False, 400, CODE_CHANNEL_UNSUPPORTED,
            f"程序化下单仅支持限价单（order_type=LIMIT），收到 {otype}",
            "channel_order_blocked_unsupported")

    if price is None:
        return GateDecision(
            False, 400, CODE_CHANNEL_UNSUPPORTED,
            "程序化下单必须带 price：插件交易只支持限价单，不猜价格",
            "channel_order_blocked_unsupported")

    return GateDecision(True, 200, "", "", "channel_order_placed")
