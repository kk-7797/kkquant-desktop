"""AI 风险建议翻译层测试：风险等级 → 仓位乘数 / 告警级别 / 证据强度。"""
from __future__ import annotations

import pytest

from quant_desk.ai.risk_advice import (
    alert_level,
    position_advice,
    risk_alert_message,
)


def test_low_risk_levels_hold_position_and_are_backtested():
    for level in (1, 2, 3):
        advice = position_advice(0.10, level, base_pct=100.0)
        assert advice["position_multiplier"] == 1.0
        assert advice["position_pct"] == pytest.approx(100.0)
        assert advice["position_action"] == "维持"
        assert advice["alert_level"] == "none"
        assert advice["evidence"] == "backtested"
        assert advice["advice_caveat"]  # 局限说明必填


def test_level_4_is_extrapolated_light_reduction():
    advice = position_advice(0.35, 4, base_pct=80.0)
    assert advice["position_multiplier"] == 0.85
    assert advice["position_pct"] == pytest.approx(68.0)
    assert advice["position_action"] == "小幅减仓"
    assert advice["alert_level"] == "P2"
    assert advice["evidence"] == "extrapolated"


def test_level_5_and_6_decrease_position_with_backtested_evidence():
    a5 = position_advice(0.55, 5, base_pct=100.0)
    assert a5["position_multiplier"] == 0.50
    assert a5["position_action"] == "明显减仓"
    assert a5["alert_level"] == "P1"
    assert a5["evidence"] == "backtested"

    a6 = position_advice(0.70, 6, base_pct=100.0)
    assert a6["position_multiplier"] == 0.30
    assert a6["position_action"] == "大幅减仓"
    assert a6["alert_level"] == "P0"
    assert a6["evidence"] == "backtested"


def test_out_of_range_level_falls_back_to_nearest_bucket():
    below = position_advice(0.1, 0)
    above = position_advice(0.9, 7)
    assert below["position_multiplier"] == 1.0   # 就近档位 1
    assert above["position_multiplier"] == 0.30  # 就近档位 6


def test_horizon_and_threshold_are_spelled_into_reason():
    advice = position_advice(0.42, 5, horizon=10, thr=0.05)
    assert "10 个交易日" in advice["advice_reason"]
    assert "5%" in advice["advice_reason"]
    assert "42.0%" in advice["advice_reason"]


def test_alert_level_threshold():
    assert alert_level(3) is None
    assert alert_level(4) == "P2"
    assert alert_level(5) == "P1"
    assert alert_level(6) == "P0"
    # 自定义更严的下限：4 档也不告警
    assert alert_level(4, min_level=5) is None
    assert alert_level(99, min_level=4) is None  # 非法档位不告警


def test_risk_alert_message_contains_symbol_probability_and_action():
    msg = risk_alert_message("600519", 0.42, 5, "偏高", horizon=10, thr=0.05)
    assert "600519" in msg
    assert "42.0%" in msg
    assert "明显减仓" in msg
