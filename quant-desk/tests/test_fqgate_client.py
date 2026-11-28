"""FQGateClient 测试：参数校验与返回值归一化（不依赖真实 FQGate 进程）。

用 FakeFQGate 替身拦截 _request，测纯逻辑：互斥校验、空入参、
list/dict 多种返回格式的归一化。
"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.clients.fqgate import FQGateClient, FQGateUnavailable


class FakeFQGate(FQGateClient):
    """拦截 _request，返回预设值或抛预设异常。"""

    def __init__(self, response: Any = None, error: Exception | None = None):
        self._fake = response
        self._error = error

    async def _request(self, method: str, path: str,
                       payload: dict | None = None) -> Any:
        if self._error:
            raise self._error
        return self._fake


# --- quote 校验 -----------------------------------------------------------

@pytest.mark.asyncio
async def test_quote_empty_securities_raises():
    with pytest.raises(ValueError, match="不能为空"):
        await FakeFQGate().quote([])


@pytest.mark.asyncio
async def test_quote_returns_dict_unchanged():
    data = {"USHA600000": {"price": 8.5}}
    assert await FakeFQGate(response=data).quote(["USHA600000"]) == data


@pytest.mark.asyncio
async def test_quote_non_dict_wrapped():
    assert await FakeFQGate(response=[1, 2]).quote(["600000"]) == {"raw": [1, 2]}


# --- klines 校验 ----------------------------------------------------------

@pytest.mark.asyncio
async def test_klines_count_must_be_positive():
    with pytest.raises(ValueError, match="正整数"):
        await FakeFQGate().klines("USHA", "600000", count=0)
    with pytest.raises(ValueError, match="正整数"):
        await FakeFQGate().klines("USHA", "600000", count=-5)


@pytest.mark.asyncio
async def test_klines_count_and_date_range_mutually_exclusive():
    with pytest.raises(ValueError, match="互斥"):
        await FakeFQGate().klines("USHA", "600000", count=100,
                                  start_date="20260101", end_date="20260131")


@pytest.mark.asyncio
async def test_klines_requires_count_or_date_range():
    with pytest.raises(ValueError, match="必须提供"):
        await FakeFQGate().klines("USHA", "600000")
    with pytest.raises(ValueError, match="必须提供"):
        await FakeFQGate().klines("USHA", "600000", start_date="20260101")


# --- klines 返回归一化 ----------------------------------------------------

@pytest.mark.asyncio
async def test_klines_list_returned_as_is():
    rows = [{"date": "2026-01-01", "close": 8.0}]
    assert await FakeFQGate(response=rows).klines("USHA", "600000", count=1) == rows


@pytest.mark.asyncio
async def test_klines_dict_with_klines_key():
    rows = [{"date": "2026-01-01"}]
    assert await FakeFQGate(response={"klines": rows}).klines("USHA", "600000", count=1) == rows


@pytest.mark.asyncio
async def test_klines_dict_with_data_key():
    rows = [{"date": "2026-01-01"}]
    assert await FakeFQGate(response={"data": rows}).klines("USHA", "600000", count=1) == rows


@pytest.mark.asyncio
async def test_klines_dict_with_items_key():
    rows = [{"date": "2026-01-01"}]
    assert await FakeFQGate(response={"items": rows}).klines("USHA", "600000", count=1) == rows


@pytest.mark.asyncio
async def test_klines_dict_with_result_key():
    rows = [{"date": "2026-01-01"}]
    assert await FakeFQGate(response={"result": rows}).klines("USHA", "600000", count=1) == rows


@pytest.mark.asyncio
async def test_klines_bare_dict_wrapped_in_list():
    row = {"date": "2026-01-01", "close": 8.0}
    result = await FakeFQGate(response=row).klines("USHA", "600000", count=1)
    assert result == [row]


@pytest.mark.asyncio
async def test_klines_non_list_non_dict_returns_empty():
    assert await FakeFQGate(response=42).klines("USHA", "600000", count=1) == []


# --- health ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_health_dict_returned():
    data = {"status": "ok"}
    assert await FakeFQGate(response=data).health() == data


@pytest.mark.asyncio
async def test_health_non_dict_wrapped():
    assert await FakeFQGate(response="ok").health() == {"raw": "ok"}


# --- 错误传播 -------------------------------------------------------------

@pytest.mark.asyncio
async def test_fqgate_unavailable_propagates():
    with pytest.raises(FQGateUnavailable):
        await FakeFQGate(error=FQGateUnavailable("down")).health()

# --- 信封解包 _unwrap_envelope -------------------------------------------

def test_unwrap_envelope_success_returns_data():
    assert FQGateClient._unwrap_envelope(
        {"code": 0, "message": "ok", "data": {"x": 1}}) == {"x": 1}


def test_unwrap_envelope_nonzero_code_raises():
    with pytest.raises(FQGateUnavailable, match="code=401"):
        FQGateClient._unwrap_envelope({"code": 401, "message": "未登录", "data": None})


def test_unwrap_envelope_non_envelope_returned_as_is():
    assert FQGateClient._unwrap_envelope({"status": "ok"}) == {"status": "ok"}
    assert FQGateClient._unwrap_envelope([1, 2]) == [1, 2]
    assert FQGateClient._unwrap_envelope(None) is None


def test_unwrap_envelope_code_none_treated_as_success():
    assert FQGateClient._unwrap_envelope(
        {"code": None, "message": "", "data": "d"}) == "d"


# --- _to_security / _conn_params ----------------------------------------

def test_to_security_dict_passthrough():
    d = {"market": "USHA", "code": "600000"}
    assert FQGateClient._to_security(d) == d


def test_to_security_str_split():
    assert FQGateClient._to_security("USHA600000") == {"market": "USHA", "code": "600000"}


def test_to_security_short_str_raises():
    with pytest.raises(ValueError, match="无法解析"):
        FQGateClient._to_security("USHA")


def test_conn_params_filters_none():
    assert FQGateClient._conn_params({"a": 1, "b": None, "c": "x"}) == {"a": 1, "c": "x"}


# --- CapturingFQGate：记录 _request 调用 ---------------------------------

class CapturingFQGate(FQGateClient):
    def __init__(self, response: Any = None):
        self._response = response
        self.calls: list[tuple[str, str, dict | None]] = []

    async def _request(self, method: str, path: str,
                       payload: dict | None = None) -> Any:
        self.calls.append((method, path, payload))
        return self._response


def _envelope(data: Any) -> dict:
    return {"code": 0, "message": "ok", "data": data}


# --- 登录类 --------------------------------------------------------------

@pytest.mark.asyncio
async def test_login_payload_and_unwrap():
    c = CapturingFQGate(response=_envelope({"connected": True}))
    result = await c.login("u", "p", service_tag="S1", imei=None)
    assert result == {"connected": True}
    m, p, pl = c.calls[0]
    assert (m, p) == ("POST", "/v1/market/session/login")
    assert pl["username"] == "u" and pl["password"] == "p"
    assert pl["service_tag"] == "S1"
    assert "imei" not in pl


@pytest.mark.asyncio
async def test_qr_begin_empty_conn():
    c = CapturingFQGate(response=_envelope({"flow_id": 7}))
    assert await c.qr_begin() == {"flow_id": 7}
    assert c.calls[0][0:2] == ("POST", "/v1/market/session/qr/begin")
    assert c.calls[0][2] == {}


@pytest.mark.asyncio
async def test_qr_poll_flow_id():
    c = CapturingFQGate(response=_envelope({"status": "waiting_for_scan"}))
    await c.qr_poll(7)
    assert c.calls[0][2] == {"flow_id": 7}


@pytest.mark.asyncio
async def test_cached_login_client_path():
    c = CapturingFQGate(response=_envelope({"connected": True}))
    await c.cached_login("C:/ths")
    assert c.calls[0][2] == {"client_path": "C:/ths"}


@pytest.mark.asyncio
async def test_logout_uses_delete():
    c = CapturingFQGate(response=_envelope({"connected": False}))
    assert await c.logout() == {"connected": False}
    assert c.calls[0][0:2] == ("DELETE", "/v1/market/session")


@pytest.mark.asyncio
async def test_login_envelope_error_raises():
    c = CapturingFQGate(response={"code": 401, "message": "未登录", "data": None})
    with pytest.raises(FQGateUnavailable, match="code=401"):
        await c.login("u", "p")


# --- 行情扩展 ------------------------------------------------------------

@pytest.mark.asyncio
async def test_trading_status_payload():
    c = CapturingFQGate(response=_envelope({"status": "交易中"}))
    assert await c.trading_status("USHA", "600000") == {"status": "交易中"}
    assert c.calls[0][2] == {"market": "USHA", "code": "600000"}


@pytest.mark.asyncio
async def test_depth_with_dict_securities():
    c = CapturingFQGate(response=_envelope({"asks": [], "bids": []}))
    await c.depth([{"market": "USHA", "code": "600000"}])
    assert c.calls[0][2] == {"securities": [{"market": "USHA", "code": "600000"}]}


@pytest.mark.asyncio
async def test_depth_with_str_securities_splits():
    c = CapturingFQGate(response=_envelope({}))
    await c.depth(["USHA600000", "USZA000001"])
    assert c.calls[0][2] == {"securities": [
        {"market": "USHA", "code": "600000"},
        {"market": "USZA", "code": "000001"}]}


@pytest.mark.asyncio
async def test_depth_empty_raises():
    with pytest.raises(ValueError, match="不能为空"):
        await CapturingFQGate().depth([])


@pytest.mark.asyncio
async def test_tick_and_corporate_action_and_intraday():
    for method_name, path in [
        ("tick", "/v1/market/history/tick"),
        ("corporate_action", "/v1/market/history/corporate-action"),
        ("intraday", "/v1/market/history/intraday"),
    ]:
        c = CapturingFQGate(response=_envelope({"ok": True}))
        await getattr(c, method_name)("USHA", "600000")
        assert c.calls[0][0:2] == ("POST", path)
        assert c.calls[0][2] == {"market": "USHA", "code": "600000"}


# --- 日历与目录 ----------------------------------------------------------

@pytest.mark.asyncio
async def test_trading_days_payload():
    c = CapturingFQGate(response=_envelope({"records": ["20260101"], "row_count": 1}))
    assert await c.trading_days("20260101", "20260131") == {"records": ["20260101"], "row_count": 1}
    assert c.calls[0][2] == {"start_date": "20260101", "end_date": "20260131"}


@pytest.mark.asyncio
async def test_trading_days_empty_raises():
    with pytest.raises(ValueError, match="必须同时提供"):
        await CapturingFQGate().trading_days("", "20260131")


@pytest.mark.asyncio
async def test_search_symbols_with_need_market():
    c = CapturingFQGate(response=_envelope({"items": []}))
    await c.search_symbols("茅台", need_market="USHA")
    assert c.calls[0][2] == {"pattern": "茅台", "need_market": "USHA"}


@pytest.mark.asyncio
async def test_search_symbols_without_need_market():
    c = CapturingFQGate(response=_envelope({"items": []}))
    await c.search_symbols("茅台")
    assert c.calls[0][2] == {"pattern": "茅台"}


@pytest.mark.asyncio
async def test_search_symbols_empty_pattern_raises():
    with pytest.raises(ValueError, match="不能为空"):
        await CapturingFQGate().search_symbols("")


@pytest.mark.asyncio
async def test_complete_code_single():
    c = CapturingFQGate(response=_envelope({}))
    await c.complete_code("6000")
    assert c.calls[0][2] == {"code": "6000"}


@pytest.mark.asyncio
async def test_complete_codes_batch():
    c = CapturingFQGate(response=_envelope({}))
    await c.complete_codes(["6000", "0000"])
    assert c.calls[0][2] == {"codes": ["6000", "0000"]}


@pytest.mark.asyncio
async def test_complete_codes_empty_raises():
    with pytest.raises(ValueError, match="不能为空"):
        await CapturingFQGate().complete_codes([])


@pytest.mark.asyncio
async def test_stock_cn_default_and_custom():
    c = CapturingFQGate(response=_envelope({}))
    await c.stock_cn()
    assert c.calls[0][2] == {"limit": 50, "offset": 0}
    c2 = CapturingFQGate(response=_envelope({}))
    await c2.stock_cn(limit=10, offset=20)
    assert c2.calls[0][2] == {"limit": 10, "offset": 20}


@pytest.mark.asyncio
async def test_stock_cn_invalid_limit_raises():
    with pytest.raises(ValueError, match="正整数"):
        await CapturingFQGate().stock_cn(limit=0)


@pytest.mark.asyncio
async def test_stock_cn_negative_offset_raises():
    with pytest.raises(ValueError, match="负"):
        await CapturingFQGate().stock_cn(offset=-1)


# --- hxfile 真实嵌套格式解析（_parse_hxfile_klines / _normalize_klines_response）---
# 结构取自对 FQGate 127.0.0.1:17281 的实测响应：records 为「分段数组→记录数组→
# 字段字典」，字段字典 key 为同花顺数字字段码（1=日期 7=开 8=高 9=低 11=收 13=量 19=额），
# value 为 {type, value} 嵌套，date 为 8 位整数（YYYYMMDD）。

_HX_KLINE_REC_1 = {
    "1": {"type": "integer", "value": 20261022},
    "7": {"type": "float", "value": 9.66},
    "8": {"type": "float", "value": 9.73},
    "9": {"type": "float", "value": 9.55},
    "11": {"type": "float", "value": 9.62},
    "13": {"type": "float", "value": 62529869.0},
    "19": {"type": "float", "value": 602885520.0},
}
_HX_KLINE_REC_2 = {
    "1": {"type": "integer", "value": 20261023},
    "7": {"type": "float", "value": 9.69},
    "8": {"type": "float", "value": 9.73},
    "9": {"type": "float", "value": 9.52},
    "11": {"type": "float", "value": 9.53},
    "13": {"type": "float", "value": 75592632.0},
    "19": {"type": "float", "value": 726344400.0},
}
_HX_ENVELOPE = {
    "code": 0, "message": "操作成功",
    "data": {"format": "hxfile", "record_count": 1,
             "records": [[_HX_KLINE_REC_1, _HX_KLINE_REC_2]]},
}
_EXPECTED_OHLCV = [
    {"date": "2026-10-22", "open": 9.66, "high": 9.73, "low": 9.55,
     "close": 9.62, "volume": 62529869.0, "amount": 602885520.0},
    {"date": "2026-10-23", "open": 9.69, "high": 9.73, "low": 9.52,
     "close": 9.53, "volume": 75592632.0, "amount": 726344400.0},
]


def test_parse_real_hxfile_envelope_to_ohlcv():
    from quant_desk.clients.fqgate import _normalize_klines_response
    assert _normalize_klines_response(_HX_ENVELOPE) == _EXPECTED_OHLCV


@pytest.mark.asyncio
async def test_klines_real_hxfile_via_client():
    rows = await FakeFQGate(response=_HX_ENVELOPE).klines("USHA", "600000", count=3)
    assert rows == _EXPECTED_OHLCV


def test_parse_hxfile_multiple_segments():
    from quant_desk.clients.fqgate import _parse_hxfile_klines
    data = {"records": [[_HX_KLINE_REC_1], [_HX_KLINE_REC_2]]}
    assert _parse_hxfile_klines(data) == _EXPECTED_OHLCV


def test_parse_hxfile_skips_record_missing_close():
    from quant_desk.clients.fqgate import _parse_hxfile_klines
    bad = {k: v for k, v in _HX_KLINE_REC_1.items() if k != "11"}  # 缺收盘 11
    rows = _parse_hxfile_klines({"records": [[bad, _HX_KLINE_REC_2]]})
    assert rows == [_EXPECTED_OHLCV[1]]  # 仅保留 OHLC 完整的记录


def test_parse_hxfile_flat_object_passthrough():
    from quant_desk.clients.fqgate import _parse_hxfile_klines
    flat = {"date": "2026-01-01", "open": 1.0, "close": 2.0}
    assert _parse_hxfile_klines({"records": [[flat]]}) == [flat]


def test_parse_hxfile_bare_scalar_values():
    from quant_desk.clients.fqgate import _parse_hxfile_klines
    bare = {  # value 已是裸值（非 {type, value} 嵌套）
        "1": 20261023, "7": 9.69, "8": 9.73, "9": 9.52,
        "11": 9.53, "13": 75592632.0, "19": 726344400.0,
    }
    assert _parse_hxfile_klines({"records": [[bare]]}) == [_EXPECTED_OHLCV[1]]


# --- 连接预算（2026-11-28 实测：FQGate 没起时不能每次等满 2 秒） ----------------

@pytest.mark.asyncio
async def test_client_connect_budget_is_tight():
    """connect 预算必须收紧到 1s 以内：本机防火墙丢 SYN 时默认预算会真的等满 2s。"""
    from quant_desk.clients.fqgate import _CONNECT_TIMEOUT_SECS

    assert _CONNECT_TIMEOUT_SECS <= 1.0
    client = FQGateClient()
    http = await client._get_client()
    assert http.timeout.connect == pytest.approx(_CONNECT_TIMEOUT_SECS)
    assert http.trust_env is False  # 回环请求不跟系统代理走
    await client.aclose()
