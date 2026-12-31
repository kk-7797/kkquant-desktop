"""数据能力层（Data Capability Layer）。

P2 起包含本地仓与取数路由；P3a 起包含证券画像/涨跌停池的派生规则，
P3b 起把派生结果投递进策略数据线并接入商城门禁（见
``KKQuant_数据能力层_实施计划.md``，编号 KKQ-IMP-DATA-001）。
"""
from __future__ import annotations

from .adjust import ADJUST_CHECK_NOTE, check_forward_consistency
from .calendar import CALENDAR_CAPABILITY, calendar_view, sync_calendar
from .catalog import CAPABILITIES, CAPABILITY_BY_ID, Capability, get_capability
from .delivery import (
    DERIVED_CAPABILITIES,
    DERIVED_LINES,
    DerivedCoverageError,
    attach_derived,
)
from .derive import (
    LIMIT_RULE_VERSION,
    SecurityProfile,
    classify_board,
    derive_adj_factors,
    derive_limit_pool,
    derive_limit_row,
    derive_profile,
    group_limit_pool_by_date,
)
from .importer import (
    FILE_IMPORT_SPECS,
    FileImporter,
    FileImportError,
    supported_import_capabilities,
)
from .probe import (
    PROBE_CASES,
    PUBLIC_PROBE_CASES,
    KKDATE_RESEARCH_PROBE_CASES,
    ProbeResult,
    classify_exception,
    probe_kkdate,
    probe_fqgate,
    probe_kkdate_research,
    probe_public_research,
)
from .registry import (
    PROVIDER_BY_ID,
    PROVIDERS,
    STATUS_LABELS,
    DataRegistry,
    Provider,
)
from .resolver import BarResolution, DataResolver
from .store import DataStore, canonical_symbol

__all__ = [
    "CAPABILITIES", "CAPABILITY_BY_ID", "Capability", "get_capability",
    "PROBE_CASES", "PUBLIC_PROBE_CASES", "KKDATE_RESEARCH_PROBE_CASES",
    "ProbeResult", "classify_exception",
    "probe_kkdate", "probe_fqgate", "probe_public_research", "probe_kkdate_research",
    "PROVIDERS", "PROVIDER_BY_ID", "STATUS_LABELS", "DataRegistry", "Provider",
    "BarResolution", "DataResolver", "DataStore", "canonical_symbol",
    "FILE_IMPORT_SPECS", "FileImportError", "FileImporter",
    "supported_import_capabilities",
    "LIMIT_RULE_VERSION", "SecurityProfile", "classify_board", "derive_profile",
    "derive_limit_row", "derive_limit_pool", "group_limit_pool_by_date",
    "derive_adj_factors",
    "DERIVED_CAPABILITIES", "DERIVED_LINES", "DerivedCoverageError",
    "attach_derived",
    "CALENDAR_CAPABILITY", "calendar_view", "sync_calendar",
    "ADJUST_CHECK_NOTE", "check_forward_consistency",
]
