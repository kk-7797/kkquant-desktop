"""身份解析与 scope 前置校验（REQ-AGT-04）。

从请求头解析 ``tenant / user / scopes``；非回环访问必须携带有效 Bearer 令牌。
``require`` 在调用上游前判定最小 scope，越权抛 ``ScopeRequired``（fail-closed）。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .scope import parse_scopes, scope_covers

__all__ = ["Identity", "IdentityResolver", "ScopeRequired", "TokenRequired"]


class ScopeRequired(PermissionError):
    """缺少执行该能力所需的 scope。"""

    def __init__(self, required: str) -> None:
        self.required = required
        super().__init__(f"缺少 scope：{required}")


class TokenRequired(PermissionError):
    """非回环访问缺少有效令牌。"""


@dataclass(frozen=True)
class Identity:
    tenant: str
    user: str
    scopes: frozenset[str]


def _header(headers: Mapping[str, str], name: str) -> str:
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return ""


class IdentityResolver:
    def __init__(self, token: str = "", require_token_non_loopback: bool = True) -> None:
        self.token = token
        self.require_token_non_loopback = require_token_non_loopback

    def resolve(self, headers: Mapping[str, str], *, is_loopback: bool = True) -> Identity:
        if not is_loopback and self.require_token_non_loopback:
            auth = _header(headers, "authorization").strip()
            expected = f"Bearer {self.token}".lower()
            if not self.token or auth.lower() != expected:
                raise TokenRequired("非回环访问需要有效 Bearer 令牌")
        tenant = _header(headers, "x-agent-tenant").strip() or "default"
        user = _header(headers, "x-agent-user").strip() or "anonymous"
        scopes = parse_scopes(_header(headers, "x-agent-scopes") or "read")
        return Identity(tenant=tenant, user=user, scopes=scopes)

    @staticmethod
    def require(identity: Identity, required_scope: str) -> None:
        if not scope_covers(identity.scopes, required_scope):
            raise ScopeRequired(required_scope)
