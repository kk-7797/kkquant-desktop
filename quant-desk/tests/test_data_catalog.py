"""数据能力词表与探测分类的纯函数测试（不碰网络、不碰库）。"""
from __future__ import annotations

import re

import pytest

from quant_desk.data.catalog import CAPABILITIES, CAPABILITY_BY_ID, get_capability
from quant_desk.data.probe import ProbeEmpty, classify_exception
from quant_desk.data.registry import (
    STATUS_ABSENT,
    STATUS_AUTH,
    STATUS_EMPTY,
    STATUS_ERROR,
    STATUS_TIMEOUT,
    STATUS_UNSUPPORTED,
)


def test_capability_ids_are_unique_and_well_formed() -> None:
    ids = [cap.id for cap in CAPABILITIES]
    assert len(ids) == len(set(ids))
    for cap_id in ids:
        assert re.fullmatch(r"[a-z][a-z0-9]*(\.[a-z0-9]+)+", cap_id), cap_id
    # 20 → 22：涨跌分布 / 成交额榜 2026-12-15 起进目录（展示用，不进数据线）
    assert len(CAPABILITIES) == 22
    assert CAPABILITY_BY_ID["bar.daily"].phase == "P0"


def test_long_term_capabilities_are_marked_planned() -> None:
    # 财务/公告 2026-12-14 起由公共研究源真投递（默认关），不再是「后续」；
    # 板块成分同日起可按板块抓取，也从「后续」移出（phase=P2，运行时未投递）
    for cap_id in ("l2.order", "lhb.detail", "flow.northbound"):
        cap = get_capability(cap_id)
        assert cap is not None and cap.planned, cap_id
    assert not get_capability("sector.member").planned  # type: ignore[union-attr]
    assert not get_capability("fundamental.report").planned  # type: ignore[union-attr]
    assert not get_capability("news.announcement").planned  # type: ignore[union-attr]
    assert not get_capability("estimate.consensus").planned  # type: ignore[union-attr]
    assert not get_capability("bar.daily").planned  # type: ignore[union-attr]


def test_derived_capabilities_do_not_claim_gateway_license() -> None:
    for cap_id in ("adj.factor", "profile.security", "limit.pool"):
        cap = get_capability(cap_id)
        assert cap is not None
        assert cap.derived is True
        assert cap.license == "derived"


@pytest.mark.parametrize("exc,expected", [
    (RuntimeError("FQGate 不可达（未安装/未启动）：127.0.0.1:17281"), STATUS_ABSENT),
    (RuntimeError("HTTP 401 未登录或登录已到期"), STATUS_AUTH),
    (RuntimeError("HTTP 404 方法不支持"), STATUS_UNSUPPORTED),
    (RuntimeError("FQGate 未响应（超过 3s）：/v1/market/health"), STATUS_TIMEOUT),
    (RuntimeError("HTTP 400 请求内容不完整：market 分组不一致"), STATUS_ERROR),
    (ValueError("参数不合法"), STATUS_ERROR),
    (ProbeEmpty("无记录"), STATUS_EMPTY),
])
def test_classify_exception_maps_to_actionable_status(exc, expected) -> None:
    status, error_class = classify_exception(exc)
    assert status == expected
    assert error_class


def test_classify_prefers_absent_over_auth_wording() -> None:
    # 受控端兜底的文案里同时出现「未启动」和「权限」，必须先判未启动
    status, _ = classify_exception(RuntimeError("FQGate 未启动，无权限访问"))
    assert status == STATUS_ABSENT
