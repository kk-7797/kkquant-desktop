"""QuantDesk 配置：环境变量优先，缺省值按本机同机部署调优。

为什么不用 pydantic-settings：本机 Python 是 3.15，尽量减少重型/可能无 wheel 的依赖，
保持 ``pip install -e .`` 在任何 3.11+ 上都干净。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default).strip() or default


def _env_int(key: str, default: int) -> int:
    try:
        return int(_env(key, str(default)))
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(_env(key, str(default)))
    except ValueError:
        return default


def _env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class FQGateConfig:
    """行情数据源：FQGate 本机网关。"""

    base_url: str = field(default_factory=lambda: _env("QD_FQGATE_URL", "http://127.0.0.1:17281"))
    timeout_secs: float = field(default_factory=lambda: _env_float("QD_FQGATE_TIMEOUT", 6.0))


@dataclass
class KKDateConfig:
    """行情数据源：kkdate 本机行情网关（默认 8787）。

    kkdate 只负责取数，不提供交易、目录、逐笔等扩展接口；客户端需要把
    「网关有什么」如实暴露给用户，不能悄悄回退到 FQGate。
    """

    base_url: str = field(default_factory=lambda: _env(
        "QD_KKDATE_URL", "http://127.0.0.1:8787"))
    timeout_secs: float = field(default_factory=lambda: _env_float("QD_KKDATE_TIMEOUT", 8.0))


def _default_kktrade_token_file() -> str:
    """kktrade 本机令牌默认路径：Windows 优先 %LOCALAPPDATA%，其余走 ~/.kktrade。"""
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    windows = Path(local) / "KK" / "KKTrade" / "local_token"
    if windows.exists():
        return str(windows)
    return str(Path.home() / ".kktrade" / "local_token")


@dataclass
class KKTradeConfig:
    """实盘通道：kktrade 本机交易网关（默认 17800）。

    ``allow_live`` 是客户端侧第二道开关；kktrade 自己的「允许写单」开关
    没打开时，PreGate 仍会把它判为未就绪，绝不会绕过。
    """

    base_url: str = field(default_factory=lambda: _env(
        "QD_KKTRADE_URL", "http://127.0.0.1:17800"))
    timeout_secs: float = field(default_factory=lambda: _env_float("QD_KKTRADE_TIMEOUT", 15.0))
    token: str = field(default_factory=lambda: _env("QD_KKTRADE_TOKEN", ""))
    token_file: str = field(default_factory=lambda: _env(
        "QD_KKTRADE_TOKEN_FILE", "") or _default_kktrade_token_file())
    account_id: str = field(default_factory=lambda: _env("QD_KKTRADE_ACCOUNT_ID", ""))
    allow_live: bool = field(default_factory=lambda: _env_bool("QD_KKTRADE_ALLOW_LIVE", False))


@dataclass
class RelayConfig:
    """内嵌 mini-relay：guling-trader 作为 WS 客户端连进来，本工程再反向调用它。

    relay 与工作台 API **共用同一个端口**（默认 18788）——单进程单端口，少一个
    要记的号码、少一处防火墙/跨域配置。因此 guling-trader 的 ``ws_endpoint``
    应填 ``127.0.0.1:18788``，其 ``_normalize_endpoint`` 会自动补全成
    ``ws://127.0.0.1:18788/api/trader-tunnel``。

    若确有隔离需要（如只把 relay 暴露给本机另一个网段），可改 ``QD_RELAY_PORT``
    并用第二个 uvicorn 实例单独挂 ``quant_desk.relay.ws_router``。
    """

    host: str = field(default_factory=lambda: _env("QD_RELAY_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _env_int("QD_RELAY_PORT", 18788))
    # 单个 RPC 等待上限。guling-trader 侧 CALL_TIMEOUT_SECS=25，这里必须更大，
    # 否则 relay 会先于受控端放弃，把「结果不可知」误报成「未提交」。
    call_timeout_secs: float = field(default_factory=lambda: _env_float("QD_RPC_TIMEOUT", 30.0))
    # 配对码有效期（秒）
    pair_code_ttl_secs: int = field(default_factory=lambda: _env_int("QD_PAIR_TTL", 300))


@dataclass
class RiskConfig:
    """风控闸门：下单前的最后一道人工可控护栏。

    默认**全关**（与 guling-trader 的 signal_risk 一致），但 dry_run 默认 True——
    首次接真实柜台时，宁可只审计不下单。
    """

    dry_run: bool = field(default_factory=lambda: _env_bool("QD_RISK_DRY_RUN", True))
    allowed_symbols: tuple[str, ...] = field(default_factory=lambda: tuple(
        s.strip() for s in _env("QD_RISK_SYMBOLS", "").split(",") if s.strip()))
    max_order_value: float = field(default_factory=lambda: _env_float("QD_RISK_MAX_ORDER_VALUE", 0))
    daily_cap: float = field(default_factory=lambda: _env_float("QD_RISK_DAILY_CAP", 0))
    max_qty: int = field(default_factory=lambda: _env_int("QD_RISK_MAX_QTY", 0))


@dataclass
class ApiConfig:
    """Web 工作台后端（Vue3 前端的 REST/WS 源）。"""

    host: str = field(default_factory=lambda: _env("QD_API_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _env_int("QD_API_PORT", 18788))
    # 默认放通 quant-desk web（5173）与 kk-desktop 壳：dev 的 5183/5199、Tauri v2 的 tauri://localhost。
    # 少放一个源时，前端 fetch 只会抛 Failed to fetch，看起来像"引擎没启动"，排查成本很高。
    # 5199 是 kk-desktop 网页端联调常用端口，漏掉它时 POST 的预检直接 400，表现为"按钮没反应"。
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        s.strip()
        for s in _env(
            "QD_CORS",
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:5183,http://127.0.0.1:5183,"
            "http://localhost:5199,http://127.0.0.1:5199,"
            "tauri://localhost,http://tauri.localhost,https://tauri.localhost",
        ).split(",")
        if s.strip()
    ))
    # Java → quant-desk 的程序化下单通道令牌（请求头 X-Channel-Token）。
    # 为空 = 程序化下单关闭（fail-closed）：不设窗口比设一个弱默认安全得多。
    channel_token: str = field(default_factory=lambda: _env("QD_CHANNEL_TOKEN", ""))


@dataclass
class AIConfig:
    """AI 训练/蒸馏推理配置。

    运行时只做推理（onnxruntime），训练（torch）在独立脚本里离线完成。
    ``model_path`` 指向蒸馏导出的 Student ONNX；为空则推理走规则基线。
    """

    enabled: bool = field(default_factory=lambda: _env_bool("QD_AI_ENABLED", True))
    model_path: str = field(default_factory=lambda: _env(
        "QD_AI_MODEL", str(Path.home() / ".quant-desk" / "ai_model.onnx")))
    feature_window: int = field(default_factory=lambda: _env_int("QD_AI_WINDOW", 30))
    horizon: int = field(default_factory=lambda: _env_int("QD_AI_HORIZON", 5))
    # 「未来大跌风险」预警模型（LightGBM 原生）。方向预测经 walk-forward 验证无
    # 可泛化 edge，而风险判别（AUC≈0.60、分档单调、跨池稳健）可用，故单列一项。
    # 为空则 /api/ai/predict 不返回 risk 字段。
    risk_model_path: str = field(default_factory=lambda: _env(
        "QD_AI_RISK_MODEL", str(Path.home() / ".quant-desk" / "ai_risk.txt")))


@dataclass
class DataConfig:
    """数据能力层开关。

    ``gate`` 默认**关**：升级后存量策略必须能照旧跑（契约默认 bar.daily），
    门禁只作为显式选择开启；开启后必需数据缺失一律 fail-closed。
    """

    gate: bool = field(default_factory=lambda: _env_bool("QD_DATA_GATE", False))
    # 公共研究源（财务/预期/公告/估值）：默认**关**。开启会出网打公开网页接口，
    # 条款与再分发许可未审核，所以必须是用户显式选择，且只在单标的上按需抓。
    public_sources: bool = field(
        default_factory=lambda: _env_bool("QD_DATA_PUBLIC_SOURCES", False))


@dataclass
class Settings:
    # 历史字段名保留为 ``fqgate``，语义已切到 kkdate：避免一次性改动所有读取点，
    # 新代码统一用下面的 ``kkdate`` 属性。
    fqgate: KKDateConfig = field(default_factory=KKDateConfig)
    kktrade: KKTradeConfig = field(default_factory=KKTradeConfig)
    relay: RelayConfig = field(default_factory=RelayConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    api: ApiConfig = field(default_factory=ApiConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    data: DataConfig = field(default_factory=DataConfig)
    data_dir: Path = field(default_factory=lambda: Path(_env(
        "QD_DATA_DIR", str(Path.home() / ".quant-desk"))))

    @property
    def kkdate(self) -> KKDateConfig:
        return self.fqgate

    def ensure_dirs(self) -> Settings:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self


_SETTINGS: Settings | None = None


def get_settings() -> Settings:
    """进程内单例（配置在生命周期内不变，避免每次调用都读环境）。"""
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = Settings().ensure_dirs()
    return _SETTINGS
