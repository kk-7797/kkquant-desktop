"""11 项决策配置化测试（Q1–Q14 默认口径与校验）。"""
from __future__ import annotations

import pytest

from quant_desk.console.settings import (
    ALLOWED_WRITE_SCOPES,
    DECISION_FIELDS,
    ConsoleSettings,
    QualityThresholds,
)


def test_defaults_cover_all_decisions_and_validate():
    settings = ConsoleSettings()
    settings.validate()
    assert len(DECISION_FIELDS) == 11
    for question, field_name in DECISION_FIELDS.items():
        assert hasattr(settings, field_name), f"{question}->{field_name} 缺失"

    data = settings.to_dict()
    assert data["quality"]["task_success_min"] == 0.90
    assert data["audit_retention_days"] == 180
    assert data["write_scope"] in ALLOWED_WRITE_SCOPES


def test_invalid_write_scope_and_audit_retention():
    with pytest.raises(ValueError):
        ConsoleSettings(write_scope="read-only").validate()
    with pytest.raises(ValueError):
        ConsoleSettings(audit_retention_days=30).validate()
    with pytest.raises(ValueError):
        ConsoleSettings(dual_sign_scope="none").validate()
    with pytest.raises(ValueError):
        ConsoleSettings(monitoring_backend="zipkin").validate()


def test_quality_thresholds_validation():
    with pytest.raises(ValueError):
        QualityThresholds(task_success_min=1.5).validate()
    with pytest.raises(ValueError):
        QualityThresholds(dangerous_actions_max=-1).validate()
    with pytest.raises(ValueError):
        QualityThresholds(false_positive_ratio_max=0).validate()


def test_from_env_overrides(monkeypatch):
    monkeypatch.setenv("QD_AGENT_WRITE_SCOPE", "read")
    monkeypatch.setenv("QD_AGENT_LLM_EGRESS", "1")
    monkeypatch.setenv("QD_AGENT_AUDIT_RETENTION_DAYS", "365")
    monkeypatch.setenv("QD_AGENT_SKILL_SOURCES", "local_knowledge,vendor")
    monkeypatch.setenv("QD_AGENT_TASK_SUCCESS_MIN", "0.95")

    settings = ConsoleSettings.from_env()
    assert settings.write_scope == "read"
    assert settings.llm_egress_enabled is True
    assert settings.audit_retention_days == 365
    assert settings.skill_sources == ("local_knowledge", "vendor")
    assert settings.quality.task_success_min == 0.95
