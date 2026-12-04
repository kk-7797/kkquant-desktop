"""kkdate 客户端：带交易所后缀的 ETF 代码必须拆成 market + 6 位码。"""
from __future__ import annotations

import pytest

from quant_desk.clients.kkdate import _split_security


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("510300.SH", ("XSHG", "510300")),
        ("159915.SZ", ("XSHE", "159915")),
        ("510300SH", ("XSHG", "510300")),
        ("159915SZ", ("XSHE", "159915")),
        ("USHA510300.SH", ("XSHG", "510300")),
        ("SZ159915.SZ", ("XSHE", "159915")),
        ("510300", ("XSHG", "510300")),
    ],
)
def test_etf_security_is_split(raw: str, expected: tuple[str, str]) -> None:
    assert _split_security(raw) == expected


def test_bad_code_still_rejected() -> None:
    with pytest.raises(ValueError):
        _split_security("ETF")
