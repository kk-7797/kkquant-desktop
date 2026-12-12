"""能力目录（Capability Catalog）：Agent 控制面的单一真值。

目录把量化系统"全部可调用接口"建模为 ``CapabilityEntry``，统一风险分级、scope、
幂等、确认与回滚声明，并同源导出 MCP tools 与 OpenAI function-calling schema。

设计约束（对齐 REQ-AGT-05～09、45）：
- 三来源采集：FastAPI ``/openapi.json``、Tauri ``generate_handler!`` IPC、wang-z 控制器 +
  ``config/agent-tools/*.json`` 契约；冲突以"运行期实际路由"优先并进入差异报告。
- 未知 ``risk_level`` 一律按 ``capital`` 处理（fail-closed），禁止直接执行。
- 覆盖率报告禁止以"少枚举"抬高分母，未纳管项必须显式白名单并写明理由与责任人。
"""

from __future__ import annotations

from .coverage import CoverageReport, build_coverage
from .exporter import assert_same_source, export, to_mcp_tools, to_openai_tools
from .merger import Conflict, MergeResult, merge_routes
from .models import (
    CAPABILITY_FIELD_GROUPS,
    CONFIRMATION_LEVELS,
    RISK_LEVELS,
    CapabilityEntry,
)
from .risk import (
    REQUIRED_CONFIRMATION,
    RiskPolicyError,
    normalize_risk_level,
    required_confirmation,
    validate_confirmation,
)
from .store import ApprovalRequired, CatalogStore, CatalogVersion

__all__ = [
    "CAPABILITY_FIELD_GROUPS",
    "CONFIRMATION_LEVELS",
    "RISK_LEVELS",
    "CapabilityEntry",
    "REQUIRED_CONFIRMATION",
    "RiskPolicyError",
    "normalize_risk_level",
    "required_confirmation",
    "validate_confirmation",
    "CoverageReport",
    "build_coverage",
    "Conflict",
    "MergeResult",
    "merge_routes",
    "assert_same_source",
    "export",
    "to_mcp_tools",
    "to_openai_tools",
    "ApprovalRequired",
    "CatalogStore",
    "CatalogVersion",
]
