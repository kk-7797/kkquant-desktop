"""引擎能力契约版本的结构守卫。

2026-11-28 深度测试 D-03：客户端实际加载的打包运行时包比源码旧一代，
二期的 409 SYNC_CONFLICT 在真机没生效，而界面上看不出来。
修法是在 /api/health 上带 ``api_contract``，客户端对照期望值提示「引擎需更新」。
这里守住三件事：常量存在且不低于 2、健康载荷里带这个字段、注释写明各版本含什么。
"""
from __future__ import annotations

from pathlib import Path

from quant_desk.api import app as app_mod


def test_api_contract_at_least_two():
    """二期能力（cloud-link 冲突裁决 + outbox 策略白名单）必须被声明。"""
    assert app_mod.API_CONTRACT >= 2


def test_health_payload_exposes_api_contract():
    """载荷里必须带 api_contract，否则客户端无从判断运行时包新旧。"""
    source = Path(app_mod.__file__).read_text(encoding="utf-8")
    assert '"api_contract": API_CONTRACT' in source


def test_contract_comment_lists_versions():
    """版本含义写在常量旁边，避免下一个人只抬数字不写内容。"""
    source = Path(app_mod.__file__).read_text(encoding="utf-8")
    assert "1 = 一期单机/在线数据域" in source
    assert "2 = 二期" in source
