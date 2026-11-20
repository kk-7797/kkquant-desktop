"""UUID v7 / client_order_id 生成测试。

guling-trader 的 dispatcher 对 client_order_id 有严格正则：
^gl-[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$
不合规直接拒单（invalid_params），所以这是下单链路的第一道硬门槛。
"""
from __future__ import annotations

import re
import time
import uuid

from quant_desk.clients.trader import _uuid7, new_client_order_id

COID_RE = re.compile(
    r"^gl-[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")


def test_uuid7_format_matches_guling_trader_regex():
    for _ in range(5000):
        assert COID_RE.match(new_client_order_id()), new_client_order_id()


def test_client_order_id_prefix():
    coid = new_client_order_id()
    assert coid.startswith("gl-"), coid


def test_uuid7_uniqueness_large_sample():
    ids = {new_client_order_id() for _ in range(20000)}
    assert len(ids) == 20000


def test_uuid7_version_bits_are_7():
    """RFC 9562: version 占 time_hi_and_version 高 4 位，第 3 段首字母必须是 7。"""
    for _ in range(1000):
        h = _uuid7()
        assert h[14] == "7", h


def test_uuid7_variant_bits_are_2():
    """RFC 9562: variant 占 clock_seq_hi_and_reserved 高 2 位，第 4 段首字母必须是 8/9/a/b。"""
    for _ in range(1000):
        h = _uuid7()
        assert h[19] in "89ab", h


def test_uuid7_timestamp_monotonic_within_same_millisecond():
    """同一毫秒内生成的 id 时间戳高位相同（随机位不同）。"""
    t = int(time.time() * 1000)
    a = _uuid7()
    b = _uuid7()
    ts_a = int(a[:8], 16) << 16 | int(a[9:13], 16)
    ts_b = int(b[:8], 16) << 16 | int(b[9:13], 16)
    assert ts_a >> 4 == t >> 4 or ts_a >> 4 == (t >> 4) + 1
    assert ts_b >> 4 == t >> 4 or ts_b >> 4 == (t >> 4) + 1


def test_uuid7_is_valid_uuid_object():
    """生成的 hex 能被 uuid.UUID 解析且 version=7。"""
    for _ in range(100):
        u = uuid.UUID(_uuid7())
        assert u.version == 7
