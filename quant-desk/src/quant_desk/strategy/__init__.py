"""策略产品线（方案 4.5）：AI 生成策略 + 我的策略库 + 策略回测。

策略是产品的第二维度——让用户的交易方法可积累、可验证、可复用。
状态流转：草稿→已验证→模拟中→已上线→已停用（可回滚版本）。
"""
from .allocation import AllocationConfig, AllocationMethod, AllocationService
from .control import ControlCommand, StrategyControlError, StrategyControlService
from .decay import (
    DEFAULT_DECAY_THRESHOLDS,
    DecayLevel,
    DecayMetric,
    DecayService,
    DecayStatus,
    DecayThresholds,
)
from .diff import (
    CodeDiffLine,
    ItemRollbackResult,
    ParamDiffItem,
    VersionDiff,
    apply_item_rollback,
    diff_versions,
)
from .draft import (
    ASSUMPTION_SPECS,
    AssumptionItem,
    AssumptionsMissing,
    DraftClarifyError,
    DraftRequest,
    DraftResponse,
    DraftSavePayload,
    DraftSaveRequest,
    build_draft,
    build_save_payload,
    parse_prompt,
    validate_assumptions,
)
from .explain import (
    BacktestExplanation,
    ExplainCheck,
    ExplainPoint,
    NumberVerification,
    build_envelope,
    build_explanation,
    verify_numbers,
)
from .loader import StrategyLoadError, load_strategy_class, make_strategy_factory
from .models import (
    SandboxCheckResult,
    Strategy,
    StrategyBacktest,
    StrategyCreate,
    StrategyStatus,
    StrategyUpdate,
    StrategyVersion,
)
from .sandbox import IMPORT_WHITELIST, check_sandbox
from .service import VALID_TRANSITIONS, StrategyService, StrategyStateError
from .store import StrategyStore
from .templates import TEMPLATES, TemplateMeta, generate_from_template

__all__ = [
    "Strategy", "StrategyCreate", "StrategyUpdate",
    "StrategyVersion", "StrategyBacktest", "StrategyStatus", "SandboxCheckResult",
    "StrategyStore", "StrategyService", "StrategyStateError", "VALID_TRANSITIONS",
    "ControlCommand", "StrategyControlError", "StrategyControlService",
    "check_sandbox", "IMPORT_WHITELIST",
    "TEMPLATES", "TemplateMeta", "generate_from_template",
    "ASSUMPTION_SPECS", "AssumptionItem", "AssumptionsMissing",
    "DraftClarifyError", "DraftRequest", "DraftResponse",
    "DraftSavePayload", "DraftSaveRequest",
    "build_draft", "build_save_payload", "parse_prompt", "validate_assumptions",
    "CodeDiffLine", "ItemRollbackResult", "ParamDiffItem", "VersionDiff",
    "apply_item_rollback", "diff_versions",
    "BacktestExplanation", "ExplainCheck", "ExplainPoint", "NumberVerification",
    "build_envelope", "build_explanation", "verify_numbers",
    "StrategyLoadError", "load_strategy_class", "make_strategy_factory",
    "DecayService", "DecayStatus", "DecayMetric", "DecayLevel",
    "DecayThresholds", "DEFAULT_DECAY_THRESHOLDS",
    "AllocationService", "AllocationConfig", "AllocationMethod",
]
