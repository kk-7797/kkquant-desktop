"""本机库归属值域映射守护测试（单机模式 / 在线模式改名）。

背景：前端归属头改成了 ``X-Owner-Scope: STANDALONE | ACCOUNT``，而本机库里的
``owner_scope`` 仍是 ``GUEST`` / ``PERSON``（190 处 SQL 字面量依赖它，不能动）。
映射只允许在这种边界发生，任何调用点自己写 ``if scope == 'STANDALONE'`` 都算漂移。

这些用例锁三件事：
1. 新旧混合值都要归一化（前端可能还在发旧头、老库里也还是旧值）；
2. 空值/未知值按单机兜底（不能因为 header 缺失就把账号数据当成单机数据，反之亦然）；
3. ``local_chat`` 的 identity 白名单接受 ``standalone|guest``，拒绝其他。
"""
from __future__ import annotations

import pytest

from quant_desk.local.scope import (
    account_scope,
    external_scope,
    guest_scope,
    normalize_scope,
    person_scope,
    scope_filter,
    standalone_scope,
    storage_scope,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("STANDALONE", "STANDALONE"),
        ("ACCOUNT", "ACCOUNT"),
        ("GUEST", "STANDALONE"),        # 旧对外值
        ("PERSON", "ACCOUNT"),          # 旧对外值
        ("standalone", "STANDALONE"),   # header 大小写不敏感
        ("account", "ACCOUNT"),
        (" Guest ", "STANDALONE"),      # 前后空格
        ("", "STANDALONE"),
        (None, "STANDALONE"),
        ("随便写的", "STANDALONE"),
    ],
)
def test_normalize_scope(raw, expected):
    assert normalize_scope(raw) == expected


def test_storage_scope_keeps_legacy_values():
    """存储值域必须与历史库一致：改了它，190 处 SQL 字面量一起失效。"""
    assert storage_scope("ACCOUNT") == "PERSON"
    assert storage_scope("PERSON") == "PERSON"
    assert storage_scope("STANDALONE") == "GUEST"
    assert storage_scope("GUEST") == "GUEST"
    assert storage_scope("") == "GUEST"


def test_external_scope_maps_back():
    assert external_scope("PERSON") == "ACCOUNT"
    assert external_scope("GUEST") == "STANDALONE"
    assert external_scope(None) == "STANDALONE"


def test_scope_filter_uses_storage_values():
    """对外 ACCOUNT 必须生成按 PERSON 过滤的片段，否则在线模式看不到自己的策略。"""
    assert "owner_scope = 'PERSON'" in scope_filter("ACCOUNT", "u-1")
    assert "owner_id = 'u-1'" in scope_filter("ACCOUNT", "u-1")
    assert scope_filter("STANDALONE") == "owner_scope = 'GUEST'"


def test_alias_functions_agree():
    assert standalone_scope() == guest_scope()
    assert account_scope("u-9") == person_scope("u-9")


def test_local_chat_identity_whitelist():
    """``/api/local/chat`` 的 identity 只认 STANDALONE/GUEST，其他一律 403。"""
    from quant_desk.api.app import LOCAL_CHAT_IDENTITIES

    assert set(LOCAL_CHAT_IDENTITIES) == {"standalone", "guest"}

def test_owner_id_is_sanitized_before_sql():
    """owner_id 来自 header，会拼进 SQL 片段：引号必须被去掉，不能改写 WHERE。"""
    from quant_desk.local.scope import sanitize_owner_id, scope_filter

    assert sanitize_owner_id("1' OR owner_scope='GUEST") == "1ORowner_scopeGUEST"
    assert sanitize_owner_id(" 42 ") == "42"
    assert sanitize_owner_id(None) == ""
    assert sanitize_owner_id("a" * 80) == "a" * 64

    fragment = scope_filter("ACCOUNT", "1' OR owner_scope='GUEST")
    assert fragment.count("'") == 4, fragment  # 只有两对包裹引号，没有额外单引号
    assert "OR owner_scope" not in fragment
