"""LLM 配置管理。

配置存 ``~/.quant-desk/llm_config.json``，与 accounts.json / allocation.json 同模式。
API Key 在本地明文存储（本机桌面应用，与 guling-trader 配置同安全等级），
但通过 GET 接口返回时会脱敏。
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

__all__ = ["LlmConfig", "LlmConfigService", "mask_api_key"]

# 支持的供应商预设（与前端 llmProviders 对齐）
PROVIDER_PRESETS = {
    "deepseek": {"base_url": "https://api.deepseek.com", "model": "deepseek-chat"},
    "openai": {"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    "qwen": {"base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-max"},
    "zhipu": {"base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4"},
    "moonshot": {"base_url": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k"},
    "custom": {"base_url": "", "model": ""},
}


@dataclass
class LlmConfig:
    """LLM 连接配置。"""
    enabled: bool = False
    provider: str = "deepseek"
    api_key: str = ""
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    temperature: float = 0.7
    max_tokens: int = 2048


def mask_api_key(key: str) -> str:
    """脱敏：只保留前后各 4 位，中间用 • 填充。"""
    if not key:
        return ""
    if len(key) <= 8:
        return "•" * len(key)
    return key[:4] + "•" * (len(key) - 8) + key[-4:]


class LlmConfigService:
    """LLM 配置读写服务。"""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path
        self.config = LlmConfig()
        self._load()

    def _load(self) -> None:
        if not self.config_path.exists():
            return
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            self.config = LlmConfig(**{
                k: data[k] for k in LlmConfig.__dataclass_fields__ if k in data
            })
        except Exception as exc:
            logger.warning("LLM 配置加载失败，使用默认值：%s", exc)

    def _save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(asdict(self.config), ensure_ascii=False, indent=2),
            encoding="utf-8")

    def get(self) -> LlmConfig:
        return self.config

    def get_masked(self) -> dict:
        """返回脱敏后的配置字典（用于 GET 接口）。"""
        d = asdict(self.config)
        d["api_key"] = mask_api_key(self.config.api_key)
        d["api_key_set"] = bool(self.config.api_key)
        return d

    def update(self, **kwargs) -> LlmConfig:
        """更新配置。api_key 为空字符串时保留原值（避免清空）。"""
        # 供应商切换时自动填充默认 base_url 和 model
        provider = kwargs.get("provider")
        if provider and provider in PROVIDER_PRESETS:
            preset = PROVIDER_PRESETS[provider]
            # 仅当用户没显式传 base_url/model 时才用预设值
            if "base_url" not in kwargs or not kwargs.get("base_url"):
                kwargs["base_url"] = preset["base_url"]
            if "model" not in kwargs or not kwargs.get("model"):
                kwargs["model"] = preset["model"]

        for k, v in kwargs.items():
            if k == "api_key" and v in (None, ""):
                continue  # 空值不覆盖
            if hasattr(self.config, k):
                setattr(self.config, k, v)

        # 类型校验
        self.config.temperature = float(self.config.temperature)
        self.config.max_tokens = int(self.config.max_tokens)

        self._save()
        return self.config

    def is_ready(self) -> bool:
        """LLM 是否可用（已启用 + 有 API Key）。"""
        return self.config.enabled and bool(self.config.api_key)
