"""请求归属上下文（批次 C2：从 ``api/app.py`` 迁出）。

迁出动机：路由拆分后 ``Depends(get_owner_context)`` 与 ``OwnerContext`` 注解需要
被 FastAPI 在路由模块里解析；留在 app 模块会形成 ``app ↔ routers`` 循环。

值域与 fail-closed 语义逐行保留：声明 ACCOUNT 却不带有效 owner_id 一律 400，
宁可拒绝请求，也不制造对所有账号可见的无主行。
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request

from ..local.scope import sanitize_owner_id, storage_scope


@dataclass
class OwnerContext:
    owner_scope: str = "GUEST"
    owner_id: str = ""


def get_owner_context(request: Request) -> OwnerContext:
    """从请求 header 提取 owner 身份，用于「单机 / 账号」数据隔离。

    - ``X-Owner-Scope`` + ``X-Owner-Id``：在线模式（登录态）由客户端注入，值为
      ``ACCOUNT``；旧客户端仍可能发 ``PERSON``，两者都认
    - ``X-KK-Local-Token``：单机模式本地请求
    - 默认：单机模式（安全默认）

    对外值域 ``STANDALONE/ACCOUNT`` 在这里一次性映射成存储值
    ``GUEST/PERSON``，下游 190 处 SQL 字面量不用动（见 ``local/scope.py``）。
    """
    scope = request.headers.get("X-Owner-Scope", "")
    if scope:
        stored = storage_scope(scope)
        owner_id = sanitize_owner_id(request.headers.get("X-Owner-Id", ""))
        # 安全修复(P1)：fail-closed。声明了账号态（PERSON）却不带有效 owner_id 时，
        # 若放行会落成 PERSON/owner_id='' 行——_owner_clause 对空 id 的兼容口子会让
        # 该行对所有账号可见。宁可拒绝请求，也不制造无主行。
        if stored == "PERSON" and not owner_id:
            raise HTTPException(
                400, "账号态请求缺少有效的 X-Owner-Id（拒绝创建对所有账号可见的无主数据）")
        return OwnerContext(owner_scope=stored, owner_id=owner_id)
    if request.headers.get("X-KK-Local-Token"):
        return OwnerContext(owner_scope=storage_scope("STANDALONE"))
    return OwnerContext()
