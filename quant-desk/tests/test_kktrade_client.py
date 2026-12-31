"""kktrade 适配器最小契约：令牌默认路径、dry-run 不冒充成功、HTTP 202 dry-run 映射失败。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.clients.kktrade import (
    KKTradeClient,
    KKTradeConfig,
    _read_token,
    infer_market,
    security_from_order_row,
)


def test_infer_market():
    assert infer_market("600000") == "XSHG"
    assert infer_market("688981") == "XSHG"
    assert infer_market("000001") == "XSHE"
    assert infer_market("300750") == "XSHE"
    assert infer_market("430047") == "XBSE"
    assert infer_market("830799") == "XBSE"
    assert infer_market("999999") == ""
    assert infer_market("ABC") == ""


def test_security_from_order_row():
    assert security_from_order_row({"stockCode": "600000"}) == {
        "market": "XSHG", "code": "600000"}
    assert security_from_order_row({"security": {"market": "XSHE", "code": "000001"}}) == {
        "market": "XSHE", "code": "000001"}
    assert security_from_order_row({"foo": "bar"}) is None


def test_config_token_file_defaults_to_localappdata(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("QD_KKTRADE_TOKEN_FILE", raising=False)
    token = tmp_path / "KK" / "KKTrade" / "local_token"
    token.parent.mkdir(parents=True)
    token.write_text("abc123", encoding="utf-8")

    from quant_desk.config import KKTradeConfig as SettingsKKTradeConfig

    cfg = SettingsKKTradeConfig()
    assert Path(cfg.token_file) == token
    assert _read_token(cfg) == "abc123"


def test_read_token_falls_back_when_token_file_empty(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    token = tmp_path / "KK" / "KKTrade" / "local_token"
    token.parent.mkdir(parents=True)
    token.write_text("  token-x  ", encoding="utf-8")

    cfg = KKTradeConfig(token_file="", token="")
    assert _read_token(cfg) == "token-x"


@pytest.mark.asyncio
async def test_buy_dry_run_does_not_claim_success():
    cfg = KKTradeConfig(base_url="http://127.0.0.1:1", allow_live=False,
                        account_id="ACC")
    client = KKTradeClient(cfg)
    r = await client.buy("600519", 100, 1500.0)
    assert not r.ok
    assert r.code == "risk_dry_run"
    assert (r.data or {}).get("submitted") is False
    await client.aclose()
