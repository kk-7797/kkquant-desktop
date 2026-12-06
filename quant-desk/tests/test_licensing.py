"""引擎侧许可准入（licensing.py）单测。

样例许可由发布者私钥签发、绑定 ``TEST-...`` 指纹：只验签/判定逻辑，
不触碰本机硬件（真实指纹在真机烟测里单独核对）。
"""
from __future__ import annotations

import json

import pytest

from quant_desk import licensing

FIXTURE_PAYLOAD = (
    "eyJlZGl0aW9uIjoicHJvIiwiZXhwaXJlc19hdCI6IjIwMzAtMTItMzFUMjM6NTk6NTkrMDg6MDAiLCJleHBpcmVzX2Vwb2NoIjoxOTI0OTYzMTk5LCJmZWF0dXJlcyI6WyJzaW0iLCJjbG91ZCJdLCJmaW5nZXJwcmludCI6IlRFU1QtMDAwMC0xMTExLTIyMjItMzMzMy00NDQ0LTU1NTUtNjY2NiIsImZvcm1hdCI6ImtrcXVhbnQtbGljZW5zZS12MSIsImlzc3VlZF9hdCI6IjIwMjYtMTItMDVUMjA6NTU6MjQrMDg6MDAiLCJpc3N1ZWRfZXBvY2giOjE3OTY0NzUzMjQsImxpY2Vuc2VfaWQiOiJmaXh0dXJlLXJ1c3QtdGVzdHMiLCJsaWNlbnNlZSI6IlJ1c3Qg5Y2V5rWLIn0="
)
FIXTURE_SIG = (
    "RuzJJqFzeqyAa8kZJdjA6Mk/81p7igNAz6BsxdljeFDj2rM8r+p+epdu9xAv2I17KcvbZCqFcDNqmP76GKhnAg=="
)
FIXTURE_FP = "TEST-0000-1111-2222-3333-4444-5555-6666"
NOW = 1_800_000_000  # 2027-01 附近：晚于签发、早于到期


def fixture_doc(payload: str = FIXTURE_PAYLOAD, sig: str = FIXTURE_SIG) -> bytes:
    return json.dumps(
        {"format": licensing.LICENSE_FILE_FORMAT, "payload": payload, "sig": sig}
    ).encode()


def test_fixture_verifies():
    payload = licensing.verify_license_bytes(fixture_doc())
    assert payload["licensee"] == "Rust 单测"
    assert payload["license_id"] == "fixture-rust-tests"
    status = licensing.evaluate(payload, FIXTURE_FP, NOW)
    assert status.authorized and status.reason == "ok"
    assert status.edition == "pro"
    assert status.days_left and status.days_left > 0


def test_tampered_payload_is_rejected():
    tampered = FIXTURE_PAYLOAD[:-1] + ("B" if FIXTURE_PAYLOAD.endswith("A") else "A")
    with pytest.raises(licensing.LicenseError) as err:
        licensing.verify_license_bytes(fixture_doc(tampered))
    assert err.value.code == "bad_signature"


def test_bad_format_rejected():
    with pytest.raises(licensing.LicenseError) as err:
        licensing.verify_license_bytes(b"not json")
    assert err.value.code == "bad_format"


def test_fingerprint_mismatch():
    payload = licensing.verify_license_bytes(fixture_doc())
    status = licensing.evaluate(payload, "2CA1-8C57-57D1-C98D-B398-5339-E6DD-48CD", NOW)
    assert not status.authorized and status.reason == "fingerprint_mismatch"


def test_expired():
    payload = licensing.verify_license_bytes(fixture_doc())
    status = licensing.evaluate(payload, FIXTURE_FP, 1_930_000_000)
    assert not status.authorized and status.reason == "expired"
    assert status.days_left is not None and status.days_left < 0


def test_not_yet_valid():
    payload = licensing.verify_license_bytes(fixture_doc())
    status = licensing.evaluate(payload, FIXTURE_FP, 1_700_000_000)
    assert not status.authorized and status.reason == "not_yet_valid"


def test_live_entitlement_requires_live_feature(monkeypatch):
    # 样例许可只有 sim/cloud：实盘应被拒
    payload = licensing.verify_license_bytes(fixture_doc())
    authorized = licensing.evaluate(payload, FIXTURE_FP, NOW)
    monkeypatch.setattr(licensing, "license_status", lambda now=None: authorized)
    allowed, why = licensing.live_entitlement()
    assert not allowed and "实盘交易" in why


def test_live_entitlement_allows_when_live_present(monkeypatch):
    payload = licensing.verify_license_bytes(fixture_doc())
    payload = dict(payload, features=["sim", "live"])
    authorized = licensing.evaluate(payload, FIXTURE_FP, NOW)
    monkeypatch.setattr(licensing, "license_status", lambda now=None: authorized)
    assert licensing.live_entitlement() == (True, "")


def test_live_entitlement_reports_expiry(monkeypatch):
    expired = licensing.LicenseStatus(
        authorized=False, reason="expired", detail="许可已于 2030-12-31 到期",
        fingerprint=FIXTURE_FP,
    )
    monkeypatch.setattr(licensing, "license_status", lambda now=None: expired)
    allowed, why = licensing.live_entitlement()
    assert not allowed and "到期" in why


def test_fingerprint_parts_stable():
    one = licensing.fingerprint_from_parts("abc-123", 0x12345678, None)
    two = licensing.fingerprint_from_parts("{ABC-123}", 0x12345678, None)
    assert one == two
    assert one is not None
    fp, components = one
    assert components == 2
    assert len(fp.split("-")) == 8 and all(len(g) == 4 for g in fp.split("-"))


def test_no_components_means_none():
    assert licensing.fingerprint_from_parts(None, None, None) is None
    # 全 0 的 GUID 视为未写入
    assert licensing.fingerprint_from_parts("00000000-0000-0000-0000-000000000000", None, None) is None


def test_enforcement_is_off_by_default(monkeypatch):
    monkeypatch.delenv("KKQUANT_LICENSE_ENFORCE", raising=False)
    assert not licensing.enforcement_enabled()
    # 默认放行：普通用户安装即可用，不读许可文件
    monkeypatch.setattr(
        licensing, "license_status",
        lambda now=None: licensing.LicenseStatus(False, "no_license", "未找到许可文件"),
    )
    assert licensing.live_allowed() == (True, "")


@pytest.mark.parametrize("value", ["1", "true", "ON", " yes "])
def test_enforcement_on_values(monkeypatch, value):
    monkeypatch.setenv("KKQUANT_LICENSE_ENFORCE", value)
    assert licensing.enforcement_enabled()


def test_enforcement_on_blocks_without_live(monkeypatch):
    monkeypatch.setenv("KKQUANT_LICENSE_ENFORCE", "1")
    no_license = licensing.LicenseStatus(False, "no_license", "未找到许可文件")
    monkeypatch.setattr(licensing, "license_status", lambda now=None: no_license)
    allowed, why = licensing.live_allowed()
    assert not allowed and "未导入许可文件" in why
