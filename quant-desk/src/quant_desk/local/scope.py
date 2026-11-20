"""本机库归属值域：对外 ``STANDALONE`` / ``ACCOUNT``，存储 ``GUEST`` / ``PERSON``。

为什么要这么分两层：
- 对外（前端 header、日志、界面文案）改成「单机模式 / 账号」这套新名字；
- 本机 SQLite 里 ``owner_scope='GUEST'`` 这个值被 **190 处** SQL 字面量直接引用
  （strategy/advice/memory 各 store、app.py 的多处过滤），改写存储值等于逐个改
  这 190 处，且老库里的历史行还要整体 UPDATE —— 收益为零、风险极大。
  所以存储值**保持不变**，映射只发生在边界（本模块 + ``get_owner_context``）。

映射表集中在这里，别在调用点写 ``if scope == 'STANDALONE'`` 之类的判断。
"""
from __future__ import annotations

import re
from typing import Literal

OwnerScope = Literal["STANDALONE", "ACCOUNT"]

#: owner_id 会拼进 SQL 片段（历史写法，190 处），必须先去噪：
#: 只留字母数字下划线连字符。带引号的恶意 header 不能把 WHERE 片段改写掉。
_OWNER_ID_UNSAFE = re.compile(r"[^0-9A-Za-z_\-]")

# 对外值 → 存储值
_STORAGE: dict[str, str] = {
    "STANDALONE": "GUEST",
    "ACCOUNT": "PERSON",
    # 旧对外值（PA-02 期间前端发的就是这两个），双读一版
    "GUEST": "GUEST",
    "PERSON": "PERSON",
    "SIGNED_IN": "PERSON",
}
# 存储值 → 对外值
_EXTERNAL: dict[str, str] = {"GUEST": "STANDALONE", "PERSON": "ACCOUNT"}


def normalize_scope(raw: str | None) -> OwnerScope:
    """任意来源的 scope 值 → 对外值域。空值按 ``STANDALONE``（安全默认）。"""
    token = (raw or "").strip().upper()
    if token in ("ACCOUNT", "PERSON", "SIGNED_IN"):
        return "ACCOUNT"
    return "STANDALONE"


def storage_scope(scope: str | None) -> str:
    """对外值（或旧值）→ 存储值（``GUEST`` / ``PERSON``）。"""
    return _STORAGE.get((scope or "").strip().upper(), "GUEST")


def external_scope(storage: str | None) -> str:
    """存储值 → 对外值（给 API 响应/日志用；库里读出来的行仍按存储值过滤）。"""
    return _EXTERNAL.get((storage or "").strip().upper(), "STANDALONE")


def sanitize_owner_id(raw: str | None) -> str:
    """账号 id 去噪：只保留字母数字与 ``_`` / ``-``，最长 64。

    这个值来自 ``X-Owner-Id`` header，而下游是把它拼进 SQL 字符串的写法
    （``owner_scope = 'PERSON' AND owner_id = '<id>'``）。不清洗就等于把
    header 当 SQL 片段用；虽然服务只绑 127.0.0.1，但"本机另一个进程"也够
    触发，属零成本加固。
    """
    return _OWNER_ID_UNSAFE.sub("", (raw or "").strip())[:64]


def scope_filter(scope: str, owner_id: str = "") -> str:
    """返回 SQL WHERE 片段，按归属过滤行。入参是对外值，内部转存储值。"""
    if storage_scope(scope) == "GUEST":
        return "owner_scope = 'GUEST'"
    return f"owner_scope = 'PERSON' AND owner_id = '{sanitize_owner_id(owner_id)}'"


def guest_scope() -> str:
    """单机模式行的过滤片段（存储值仍是 ``GUEST``）"""
    return "owner_scope = 'GUEST'"


def standalone_scope() -> str:
    """``guest_scope`` 的新名字（同一件事，避免新代码又写旧名）"""
    return guest_scope()


def person_scope(owner_id: str) -> str:
    """账号模式行的过滤片段（存储值仍是 ``PERSON``）"""
    return f"owner_scope = 'PERSON' AND owner_id = '{sanitize_owner_id(owner_id)}'"


def account_scope(owner_id: str) -> str:
    """``person_scope`` 的新名字"""
    return person_scope(owner_id)
