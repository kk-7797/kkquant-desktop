"""W8-2 游客态零出网 / 遥测默认关闭：守住"没有的东西不要再被加回来"。

三条不变量：
1. 本地 LLM 默认关闭，没配 Key 不算可用（AI 是可选增强，不是默认外呼）；
2. 源码里出现的外部域名只能落在 LLM 供应商配置里；其余一律 127.0.0.1 / localhost；
3. 仓库里没有任何埋点 / 崩溃上报 SDK 的名字。

以后谁把 `config.enabled` 默认改成 True、或在别的模块里写死一个云地址，
这三条会先红。
"""

from __future__ import annotations

import re
from pathlib import Path

from quant_desk.llm_config import LlmConfig

SRC = Path(__file__).resolve().parents[1] / "src" / "quant_desk"

#: 允许出现外部 https 域名的模块（供应商基址 / 公共研究源，且都要用户显式开启才用）
EXTERNAL_URL_ALLOWED = {"llm_config.py", "public_research.py"}

BANNED_SDK = re.compile(r"sentry|bugsnag|umeng|mixpanel|posthog|google_analytics|gtag", re.I)
EXTERNAL_URL = re.compile(r"https://([A-Za-z0-9._-]+)")
#: 本机域名（CORS 白名单里的 tauri.localhost 之类，不是出网地址）
LOOPBACK_HOSTS = {"localhost", "tauri.localhost", "127.0.0.1"}


def test_llm_defaults_off_and_not_ready_without_key():
    cfg = LlmConfig()
    assert cfg.enabled is False
    assert cfg.api_key == ""
    assert (cfg.enabled and bool(cfg.api_key)) is False


def test_only_llm_config_declares_external_hosts():
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        if path.name in EXTERNAL_URL_ALLOWED:
            continue
        for match in EXTERNAL_URL.finditer(path.read_text(encoding="utf-8")):
            if match.group(1) in LOOPBACK_HOSTS:
                continue
            offenders.append(f"{path.relative_to(SRC)} -> {match.group(0)}")
    assert offenders == []


def test_public_research_egress_is_gated_by_default():
    """公共研究源是唯一的额外外部域名：默认必须关，且关着时客户端不出网。"""
    from quant_desk.clients.public_research import PublicResearchClient
    from quant_desk.config import DataConfig

    assert DataConfig().public_sources is False
    assert PublicResearchClient().enabled is False


def test_no_telemetry_or_crash_sdk_in_source():
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if BANNED_SDK.search(text):
            offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


def test_local_gateway_defaults_stay_on_loopback():
    from quant_desk.config import Settings

    settings = Settings()
    for key in ("fqgate", "api", "market"):
        value = getattr(settings, key, None)
        if value is None or not hasattr(value, "base_url"):
            continue
        assert "127.0.0.1" in value.base_url or "localhost" in value.base_url
