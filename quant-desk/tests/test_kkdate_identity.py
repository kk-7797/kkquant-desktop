"""用量归属：桌面端必须自报家门，否则 kkdate 只认得出「Python 脚本」。"""
from __future__ import annotations

import httpx
import pytest

from quant_desk.clients.kkdate import CLIENT_LABEL, KKDateClient, header_value


def test_header_value_percent_encodes_chinese() -> None:
    """HTTP 头只能是 ISO-8859-1，中文必须编码后才能发出去。"""
    assert header_value("KKTrade/1.2") == "KKTrade/1.2"
    encoded = header_value(CLIENT_LABEL)
    assert encoded.isascii()
    assert encoded != CLIENT_LABEL
    # 服务端 unquote 回来必须还是同一个名字
    import urllib.parse

    assert urllib.parse.unquote(encoded) == CLIENT_LABEL


def test_default_headers_name_the_terminal() -> None:
    headers = KKDateClient("http://127.0.0.1:8787")._headers()
    assert headers["X-KKDate-Client"] == header_value(CLIENT_LABEL)
    # 不设 UA 时 httpx 会发 python-httpx/…，用量页只会归成「Python 脚本」
    assert headers["User-Agent"].startswith("kkquant-desktop/")
    assert "X-KKDate-Account" not in headers
    assert "X-KKDate-Token" not in headers


@pytest.mark.asyncio
async def test_session_identity_rides_on_every_request() -> None:
    """登记过的账号/令牌要真的出现在请求里，并且建连之后登记也生效。"""
    seen: list[httpx.Headers] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers)
        return httpx.Response(200, json={"data": []})

    client = KKDateClient("http://kkdate.test")
    client._client = httpx.AsyncClient(
        base_url=client.base_url,
        headers=client._headers(),
        transport=httpx.MockTransport(handler),
    )
    await client._get("/v1/quote")
    client.set_session(account="zhang", token="tk")
    await client._get("/v1/quote")

    assert "X-KKDate-Account" not in seen[0]
    assert seen[1]["X-KKDate-Account"] == "zhang"
    assert seen[1]["X-KKDate-Token"] == "tk"
    # 终端身份一直在，不会因为换了账号就丢
    assert seen[1]["X-KKDate-Client"] == header_value(CLIENT_LABEL)
    await client.aclose()


@pytest.mark.asyncio
async def test_session_can_be_cleared_on_logout() -> None:
    client = KKDateClient()
    client.set_session(account="zhang")
    client.set_session(account="")
    assert "X-KKDate-Account" not in client._headers()


def test_account_only_update_keeps_the_token() -> None:
    """桌面端登录后只报账号：顺手把令牌清空会把之前换来的会话一起抹掉。"""
    client = KKDateClient()
    client.set_session(account="zhang", token="tk")
    client.set_session(account="li")
    assert client._headers()["X-KKDate-Account"] == "li"
    assert client._headers()["X-KKDate-Token"] == "tk"
