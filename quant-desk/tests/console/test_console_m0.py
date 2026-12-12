"""M0 控制面安全基线单测（T-AGT-001/002/008，REQ-AGT-02/04/35）。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from quant_desk.console.audit import AuditRecord, AuditRecorder, AuditUnavailable
from quant_desk.console.auth import IdentityResolver, ScopeRequired, TokenRequired
from quant_desk.console.config import ConsoleConfig, ConsoleSecurityError
from quant_desk.console.masking import mask_args, mask_text
from quant_desk.console.scope import parse_scopes, scope_covers


# ---------------------------------------------------------------------------
# 安全配置：回环默认 / 非回环拒绝
# ---------------------------------------------------------------------------
def test_loopback_config_is_allowed():
    ConsoleConfig(host="127.0.0.1").validate()


def test_non_loopback_without_token_is_rejected():
    with pytest.raises(ConsoleSecurityError):
        ConsoleConfig(host="0.0.0.0", token="").validate()


def test_non_loopback_without_origins_is_rejected():
    with pytest.raises(ConsoleSecurityError):
        ConsoleConfig(host="0.0.0.0", token="secret", allowed_origins=()).validate()


def test_non_loopback_with_token_and_origins_is_allowed():
    ConsoleConfig(host="0.0.0.0", token="secret",
                  allowed_origins=("https://ops.example",)).validate()


# ---------------------------------------------------------------------------
# scope 最小权限
# ---------------------------------------------------------------------------
def test_scope_covers_hierarchy():
    assert scope_covers(parse_scopes("capital"), "read")
    assert scope_covers(parse_scopes("capital"), "capital")
    assert not scope_covers(parse_scopes("read"), "capital")
    assert parse_scopes("read,bogus") == frozenset({"read"})


# ---------------------------------------------------------------------------
# 身份解析
# ---------------------------------------------------------------------------
def test_loopback_identity_defaults_to_read():
    identity = IdentityResolver().resolve({}, is_loopback=True)
    assert identity.tenant == "default"
    assert "read" in identity.scopes


def test_non_loopback_requires_valid_bearer():
    resolver = IdentityResolver(token="t0ken")
    with pytest.raises(TokenRequired):
        resolver.resolve({}, is_loopback=False)
    identity = resolver.resolve({"Authorization": "Bearer t0ken"}, is_loopback=False)
    assert identity.user == "anonymous"


def test_require_rejects_insufficient_scope():
    resolver = IdentityResolver()
    identity = resolver.resolve({"X-Agent-Scopes": "read"}, is_loopback=True)
    with pytest.raises(ScopeRequired):
        resolver.require(identity, "capital")


# ---------------------------------------------------------------------------
# 脱敏
# ---------------------------------------------------------------------------
def test_mask_args_hides_sensitive_keys_and_accounts():
    masked = mask_args({"account_no": "88888888", "qty": 100,
                        "nested": [{"token": "abc"}]})
    assert masked["account_no"] == "***"
    assert masked["qty"] == 100
    assert masked["nested"][0]["token"] == "***"


def test_mask_text_masks_bearer_and_long_digits():
    text = "用它 Authorization: Bearer abc.def 转账 1234567890 元"
    masked = mask_text(text)
    assert "Bearer ***" in masked
    assert "1234567890" not in masked
    assert masked.startswith("用它")


# ---------------------------------------------------------------------------
# 审计：调用前落库 + 检索 + fail-closed
# ---------------------------------------------------------------------------
def test_audit_pre_record_persisted_and_searchable(tmp_path: Path):
    recorder = AuditRecorder(tmp_path / "audit.sqlite3")
    record = AuditRecord(session_id="s1", capability_id="add_user",
                         risk_level="reversible_write", trace_id="t1",
                         result="pending")
    recorder.record_pre(record)
    pre = recorder.search(trace_id="t1")
    assert len(pre) == 1 and pre[0]["phase"] == "pre"

    deny = AuditRecord(session_id="s1", event_type="deny", trace_id="t2")
    recorder.record_post(deny)
    assert len(recorder.search(event_type="deny")) == 1


def test_audit_unavailable_raises_fail_closed(tmp_path: Path, monkeypatch):
    recorder = AuditRecorder(tmp_path / "audit.sqlite3")

    def _boom() -> sqlite3.Connection:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(recorder, "_connect", _boom)
    with pytest.raises(AuditUnavailable):
        recorder.record_pre(AuditRecord(session_id="s1"))


def test_audit_dumps_args_is_deterministic():
    text = AuditRecorder.dumps_args({"b": 2, "a": 1})
    assert text == '{"a": 1, "b": 2}'
