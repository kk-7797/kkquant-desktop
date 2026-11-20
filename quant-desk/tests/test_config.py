"""config.py 测试：环境变量解析与默认值。

配置错误会导致连错端口/错 URL，且风控默认值错 = 实盘误下单，所以每个解析器都要覆盖。
"""
from __future__ import annotations

from pathlib import Path

from quant_desk import config


def test_env_bool_truthy_values(monkeypatch):
    for val in ("1", "true", "TRUE", "yes", "on", "On"):
        monkeypatch.setenv("TEST_BOOL", val)
        assert config._env_bool("TEST_BOOL", False) is True


def test_env_bool_falsy_values(monkeypatch):
    for val in ("0", "false", "no", "off", "", "anything"):
        monkeypatch.setenv("TEST_BOOL", val)
        assert config._env_bool("TEST_BOOL", True) is False


def test_env_bool_default_when_unset(monkeypatch):
    monkeypatch.delenv("TEST_BOOL", raising=False)
    assert config._env_bool("TEST_BOOL", True) is True
    assert config._env_bool("TEST_BOOL", False) is False


def test_env_int_fallback_on_bad_value(monkeypatch):
    monkeypatch.setenv("TEST_INT", "not-a-number")
    assert config._env_int("TEST_INT", 42) == 42


def test_env_float_fallback_on_bad_value(monkeypatch):
    monkeypatch.setenv("TEST_FLOAT", "bad")
    assert config._env_float("TEST_FLOAT", 3.14) == 3.14


def test_env_strips_whitespace(monkeypatch):
    monkeypatch.setenv("TEST_STR", "  hello  ")
    assert config._env("TEST_STR", "default") == "hello"


def test_env_empty_string_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("TEST_STR", "   ")
    assert config._env("TEST_STR", "default") == "default"


def test_risk_config_defaults_are_safe():
    cfg = config.RiskConfig()
    assert cfg.dry_run is True
    assert cfg.allowed_symbols == ()
    assert cfg.max_order_value == 0
    assert cfg.daily_cap == 0
    assert cfg.max_qty == 0


def test_risk_config_symbols_parsed_from_env(monkeypatch):
    monkeypatch.setenv("QD_RISK_SYMBOLS", "600000, 000001 ,600519")
    cfg = config.RiskConfig()
    assert cfg.allowed_symbols == ("600000", "000001", "600519")


def test_api_config_cors_defaults():
    cfg = config.ApiConfig()
    assert "http://localhost:5173" in cfg.cors_origins
    assert "http://127.0.0.1:5173" in cfg.cors_origins


def test_relay_config_timeout_greater_than_guling_trader():
    """relay 超时必须 > guling-trader 的 CALL_TIMEOUT_SECS(25s)，
    否则 relay 先放弃会把「不可知」误报成「未提交」。"""
    cfg = config.RelayConfig()
    assert cfg.call_timeout_secs > 25


def test_get_settings_is_singleton(monkeypatch):
    monkeypatch.setenv("QD_DATA_DIR", "/tmp/quant-desk-test-singleton")
    config._SETTINGS = None
    s1 = config.get_settings()
    s2 = config.get_settings()
    assert s1 is s2


def test_ensure_dirs_creates_data_dir(monkeypatch, tmp_path: Path):
    target = tmp_path / "qd-data"
    monkeypatch.setenv("QD_DATA_DIR", str(target))
    config._SETTINGS = None
    s = config.get_settings()
    assert s.data_dir.exists()
    assert s.data_dir.is_dir()
