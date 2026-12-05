"""策略产品线契约（S3 / B3）：模型、控制命令、草稿、模板与衰减状态。

客户端只做请求校验与展示，策略生成/校验/衰减判定仍在私有模块（kkcore）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, Field

__all__ = [
    "Strategy", "StrategyCreate", "StrategyUpdate",
    "StrategyVersion", "StrategyBacktest",
    "StrategyStatus", "SandboxCheckResult",
    "ControlCommand", "StrategyControlError", "StrategyStateError",
    "Intent", "AssumptionItem", "AssumptionsMissing", "DraftClarifyError",
    "DraftRequest", "DraftSaveRequest", "BacktestHint",
    "DraftSavePayload", "DraftResponse",
    "TemplateMeta", "TEMPLATES",
    "DecayLevel", "DecayMetric", "DecayStatus",
    "ParamDiffItem", "CodeDiffLine", "VersionDiff", "ItemRollbackResult",
    "ExplainPoint", "ExplainCheck", "NumberVerification", "BacktestExplanation",
    "PlazaStrategy", "AllocationMethod", "StrategyAllocation",
]

StrategyStatus = Literal["draft", "verified", "simulating", "live", "stopped"]
Intent = Literal["sma_cross", "rsi_reversal", "boll_breakout", "macd_cross", "kdj_reversal"]
DecayLevel = str  # "green" / "yellow" / "orange" / "red"


class StrategyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="策略名称")
    description: str = Field("", description="策略描述")
    code: str = Field(..., min_length=1, description="策略 Python 代码")
    params: dict[str, Any] = Field(default_factory=dict, description="策略参数")
    explanation: str = Field("", description="这条策略在赌什么（强制解释）")
    tags: list[str] = Field(default_factory=list)
    source: Literal["octop", "web", "cli"] = Field("octop")
    # 数据契约：不传就按 bar.daily 推断（存量策略零改动）。同时接受
    # snake_case 与 camelCase，前端无需为这一个字段改惯例。
    data_requirements: dict[str, Any] | None = Field(
        default=None,
        validation_alias=AliasChoices("data_requirements", "dataRequirements"))


class StrategyUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    code: str | None = None
    # params 默认按**增量合并**：只传 {fast:10} 不会把 template/assumptions 冲掉。
    # 真的要整块替换（例如换模板）时把 replace_params 置 True。
    params: dict[str, Any] | None = None
    replace_params: bool = False
    explanation: str | None = None
    tags: list[str] | None = None
    status: StrategyStatus | None = None
    # None = 不改契约；{} 也视为显式「回到默认推断」，与不传区分开
    data_requirements: dict[str, Any] | None = Field(
        default=None,
        validation_alias=AliasChoices("data_requirements", "dataRequirements"))


class Strategy(BaseModel):
    id: str
    name: str
    description: str = ""
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    status: StrategyStatus = "draft"
    version: int = 1
    explanation: str = ""
    tags: list[str] = Field(default_factory=list)
    source: str = "octop"
    created_at: str
    updated_at: str
    # 远程 STOP 前的状态与版本：START 时据此恢复，NULL 表示老数据（按 simulating 处理）
    status_before_stop: str | None = None
    version_before_stop: int | None = None
    # D3 转存前置：策略存储状态与云端身份。local_only 时 run_target 只能是 local。
    storage_state: Literal["local_only", "cloud_linked"] = "local_only"
    cloud_id: str | None = None
    rev: int = 0
    run_target: Literal["local", "cloud"] = "local"
    # 数据契约（来自 strategy_data_req，当前版本）；老库/未声明时是推断值
    data_requirements: dict[str, Any] = Field(default_factory=dict)


class StrategyVersion(BaseModel):
    strategy_id: str
    version: int
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    # 该版本保存时的数据契约：回滚代码时契约要跟着回去，否则 v3 的代码
    # 会拿着 v5 的数据声明跑
    data_requirements: dict[str, Any] = Field(default_factory=dict)


class StrategyBacktest(BaseModel):
    id: str
    strategy_id: str
    market: str
    code: str
    count: int
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class SandboxCheckResult(BaseModel):
    """沙箱校验结果。"""
    passed: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class StrategyControlError(Exception):
    """控制被拒；``code`` 直接作为接口错误码返回。"""

    def __init__(self, code: str, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class StrategyStateError(ValueError):
    """非法状态转移。"""


@dataclass
class ControlCommand:
    action: str
    idempotency_key: str
    source: str = "REMOTE_MOBILE"
    device_id: str | None = None


class AssumptionItem(BaseModel):
    key: str
    label: str
    value: str = ""
    required: bool = True
    # inferred=模型/默认值推断，user=用户原话或入参给的，missing=缺
    source: Literal["inferred", "user", "missing"] = "inferred"
    hint: str = ""


class DraftClarifyError(ValueError):
    """认不出意图：只返回问题，不返回草稿。"""

    def __init__(self, questions: list[str], recognized: list[str] | None = None) -> None:
        super().__init__("；".join(questions))
        self.questions = questions
        self.recognized = recognized or []


class DraftRequest(BaseModel):
    prompt: str = Field(..., min_length=2, description="用户原话")
    market: str | None = None
    symbol: str | None = None
    timeframe: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, str] = Field(default_factory=dict)


class DraftSaveRequest(DraftRequest):
    """保存草稿：假设必须补齐；允许用户改过代码（改过也要重新过沙箱）。"""

    name: str | None = None
    description: str = ""
    code: str | None = Field(None, description="用户改过的代码；为空则按原话重新生成")
    tags: list[str] = Field(default_factory=list)
    source: Literal["octop", "web", "cli"] = "web"
    auto_backtest: bool = Field(False, description="是否立刻回测（离线样例数据未就绪时保持 False）")


class BacktestHint(BaseModel):
    market: str
    code: str
    count: int = 250
    interval: str = "day"


class AssumptionsMissing(ValueError):
    """假设没填齐：保存被拒绝。"""

    def __init__(self, missing: list[str], labels: list[str]) -> None:
        super().__init__("未填假设：" + "、".join(labels))
        self.missing = missing
        self.labels = labels


class DraftSavePayload(BaseModel):
    """保存草稿的中间结果：把所有"能不能存"的判断收在一处，API 层只做转述。"""

    ok: bool
    code: str
    sandbox: SandboxCheckResult
    params: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, str] = Field(default_factory=dict)
    explanation: str = ""
    name: str = ""
    missing: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str = ""


class DraftResponse(BaseModel):
    ok: bool = True
    intent: Intent
    intent_label: str
    template: str
    name: str
    code: str
    explanation: str
    params: dict[str, Any]
    sandbox: SandboxCheckResult
    assumptions: list[AssumptionItem]
    missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    backtest: BacktestHint


class TemplateMeta:
    name: str
    label: str
    description: str
    params: dict[str, dict[str, Any]]  # {param: {type, default, min, max, label}}

    def __init__(self, name, label, description, params):
        self.name = name
        self.label = label
        self.description = description
        self.params = params


TEMPLATES: dict[str, TemplateMeta] = {
    "sma_cross": TemplateMeta(
        name="sma_cross",
        label="双均线交叉",
        description="快均线上穿慢均线买入，下穿卖出。赌趋势延续。",
        params={
            "fast": {"type": "int", "default": 5, "min": 2, "max": 60, "label": "快线周期"},
            "slow": {"type": "int", "default": 20, "min": 5, "max": 120, "label": "慢线周期"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "rsi_reversal": TemplateMeta(
        name="rsi_reversal",
        label="RSI 反转",
        description="RSI 低于超卖线买入，高于超买线卖出。赌均值回归。",
        params={
            "period": {"type": "int", "default": 14, "min": 2, "max": 60, "label": "RSI 周期"},
            "oversold": {"type": "int", "default": 30, "min": 1, "max": 50, "label": "超卖线"},
            "overbought": {"type": "int", "default": 70, "min": 50, "max": 99, "label": "超买线"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "boll_breakout": TemplateMeta(
        name="boll_breakout",
        label="布林带突破",
        description="收盘价突破上轨买入，跌破中轨卖出。赌波动率突破后的趋势。",
        params={
            "period": {"type": "int", "default": 20, "min": 5, "max": 60, "label": "布林带周期"},
            "devfactor": {"type": "float", "default": 2.0, "min": 1.0, "max": 3.0, "label": "标准差倍数"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "macd_cross": TemplateMeta(
        name="macd_cross",
        label="MACD 金叉",
        description="MACD 金叉买入，死叉卖出。赌中期趋势。",
        params={
            "fast": {"type": "int", "default": 12, "min": 2, "max": 30, "label": "快线 EMA"},
            "slow": {"type": "int", "default": 26, "min": 5, "max": 60, "label": "慢线 EMA"},
            "signal": {"type": "int", "default": 9, "min": 2, "max": 30, "label": "信号线"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
    "kdj_reversal": TemplateMeta(
        name="kdj_reversal",
        label="KDJ 反转",
        description="J 值低于买入线买入，高于卖出线卖出。赌超买超卖后的均值回归。",
        params={
            "period": {"type": "int", "default": 9, "min": 3, "max": 60, "label": "KDJ 周期"},
            "k_smooth": {"type": "int", "default": 3, "min": 1, "max": 10, "label": "K 平滑"},
            "d_smooth": {"type": "int", "default": 3, "min": 1, "max": 10, "label": "D 平滑"},
            "j_buy": {"type": "float", "default": 5.0, "min": -50.0, "max": 50.0, "label": "J 买入线"},
            "j_sell": {"type": "float", "default": 80.0, "min": 50.0, "max": 150.0, "label": "J 卖出线"},
            "ratio": {"type": "float", "default": 0.95, "min": 0.1, "max": 1.0, "label": "仓位比例"},
        },
    ),
}


@dataclass
class DecayMetric:
    name: str
    label: str
    value: float
    threshold: float
    triggered: bool
    level: DecayLevel


@dataclass
class DecayStatus:
    strategy_id: str
    overall_level: DecayLevel
    metrics: list[DecayMetric] = field(default_factory=list)
    action: str = ""          # none / warn / pause / stop
    action_reason: str = ""
    can_disable: bool = False  # 永远 False，不可关闭


class ParamDiffItem(BaseModel):
    key: str
    label: str
    old: Any = None
    new: Any = None
    changed: bool = False
    # params=模板参数；assumptions=回测前提；meta=来源标记
    group: Literal["params", "assumptions", "meta"] = "params"
    restorable: bool = False


class CodeDiffLine(BaseModel):
    kind: Literal["+", "-", " "] = " "
    text: str


class VersionDiff(BaseModel):
    strategy_id: str
    from_version: int
    to_version: int
    params: list[ParamDiffItem] = Field(default_factory=list)
    code_changed: bool = False
    code_lines: list[CodeDiffLine] = Field(default_factory=list)
    code_truncated: bool = False
    restorable: bool = False
    restorable_reason: str = ""
    changed_count: int = 0


class ItemRollbackResult(BaseModel):
    ok: bool
    strategy: dict[str, Any] | None = None
    applied: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    code: str = ""
    sandbox: SandboxCheckResult | None = None
    error: str = ""


class ExplainPoint(BaseModel):
    key: str
    text: str
    refs: list[str] = Field(default_factory=list)


class ExplainCheck(BaseModel):
    key: str
    label: str
    verdict: Literal["ok", "warn", "unknown"] = "ok"
    detail: str = ""
    refs: list[str] = Field(default_factory=list)


class NumberVerification(BaseModel):
    total: int = 0
    verified: int = 0
    unverified: list[str] = Field(default_factory=list)
    passed: bool = False


class BacktestExplanation(BaseModel):
    strategy_id: str
    backtest_id: str
    generated_at: str
    has_report: bool = False
    market_source: str = ""
    metrics: list[ExplainPoint] = Field(default_factory=list)
    sample: list[ExplainPoint] = Field(default_factory=list)
    overfitting: list[ExplainCheck] = Field(default_factory=list)
    failure_conditions: list[ExplainPoint] = Field(default_factory=list)
    limits: list[str] = Field(default_factory=list)
    verification: NumberVerification = Field(default_factory=NumberVerification)


class PlazaStrategy:
    """广场策略条目。"""

    def __init__(self, id: str, name: str, description: str, code: str,
                 author: str, tags: list[str], source: str,
                 created_at: str, downloads: int = 0,
                 explanation: str = "",
                 data_requirements: dict[str, Any] | None = None):
        self.id = id
        self.name = name
        self.description = description
        self.code = code
        self.author = author
        self.tags = tags
        self.source = source            # official / community
        self.created_at = created_at
        self.downloads = downloads
        self.explanation = explanation
        self.data_requirements = data_requirements

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "description": self.description,
            "code": self.code, "author": self.author, "tags": self.tags,
            "source": self.source, "created_at": self.created_at,
            "downloads": self.downloads, "explanation": self.explanation,
            "dataRequirements": self.data_requirements,
        }


AllocationMethod = str  # "equal" / "sharpe" / "risk_parity" / "fixed"


@dataclass
class StrategyAllocation:
    strategy_id: str
    method: AllocationMethod = "equal"
    fixed_capital: float = 0.0       # fixed 模式下的固定资金上限
    weight: float = 1.0              # 权重（equal/sharpe/risk_parity 用）
    used_capital: float = 0.0        # 已用资金（当日）
