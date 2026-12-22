"""程序化下单准入闸门测试（Phase D）。

DoD：令牌未配置 → 503（fail-closed）；令牌错/缺失 → 403；通道不在白名单、
非限价单、缺价 → 400；全部合规才放行。

为什么单测闸门函数而不是起整个 app：``/api/order/channel`` 的判定逻辑全在
:func:`check_channel_order_access` 里，路由层只做「判定 → 审计 → 调用客户端」，
把判定钉死比走 HTTP 更能防回归。
"""
from __future__ import annotations

from quant_desk.local.order_gate import (
    CHANNEL_ORDER_CHANNELS,
    CODE_CHANNEL_DISABLED,
    CODE_CHANNEL_UNAUTHORIZED,
    CODE_CHANNEL_UNSUPPORTED,
    check_channel_order_access,
)


def _call(**kw):
    base = dict(
        expected_token="s3cret",
        provided_token="s3cret",
        channel="kktrade",
        order_type="LIMIT",
        price=10.5,
    )
    base.update(kw)
    return check_channel_order_access(**base)


def test_disabled_when_token_not_configured():
    d = _call(expected_token="")
    assert d.ok is False
    assert d.status == 503
    assert d.code == CODE_CHANNEL_DISABLED
    assert d.audit_action == "channel_order_blocked_disabled"


def test_blank_expected_token_is_also_disabled():
    assert _call(expected_token="   ").status == 503


def test_missing_token_is_unauthorized():
    d = _call(provided_token=None)
    assert d.status == 403 and d.code == CODE_CHANNEL_UNAUTHORIZED


def test_blank_token_is_unauthorized():
    assert _call(provided_token="  ").status == 403


def test_wrong_token_is_unauthorized():
    d = _call(provided_token="wrong")
    assert d.status == 403 and d.code == CODE_CHANNEL_UNAUTHORIZED


def test_channel_whitelist_only_fqgate():
    assert frozenset({"kktrade"}) == CHANNEL_ORDER_CHANNELS
    d = _call(channel="guling")
    assert d.status == 400 and d.code == CODE_CHANNEL_UNSUPPORTED
    assert "guling" in d.message


def test_blank_channel_is_rejected():
    assert _call(channel="").status == 400


def test_only_limit_order_allowed():
    d = _call(order_type="FIVE_LEVEL_IOC")
    assert d.status == 400 and d.code == CODE_CHANNEL_UNSUPPORTED
    assert "限价" in d.message


def test_price_is_required():
    d = _call(price=None)
    assert d.status == 400 and "price" in d.message


def test_all_good_passes():
    d = _call()
    assert d.ok is True
    assert d.status == 200
    assert d.audit_action == "channel_order_placed"
