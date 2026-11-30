"""P1 数据契约：manifest 推断/校验 + 版本随动 + 运行前门禁。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.backtest import run_backtest, sample_klines
from quant_desk.data.bundle import build_bundle
from quant_desk.data.gate import check_manifest
from quant_desk.data.manifest import (
    ManifestError,
    infer_manifest,
    normalize_manifest,
    runtime_unsupported,
)
from quant_desk.strategy import (
    StrategyCreate,
    StrategyStore,
    StrategyUpdate,
)

_CODE = "class S:\n    pass"


def _matrix(**statuses: str) -> list[dict]:
    """构造最小能力矩阵：只给需要的几项，其余视为没有来源。"""
    labels = {"bar.daily": "日线 OHLCV", "fundamental.report": "财务报告",
              "universe.cn": "全 A 目录"}
    return [{
        "id": cap, "label": labels.get(cap, cap), "status": status,
        "statusLabel": status,
        "providers": [{"id": "fqgate", "label": "FQGate 本机网关",
                       "status": status, "statusLabel": status}],
    } for cap, status in statuses.items()]


# --- manifest ---------------------------------------------------------------

def test_default_manifest_only_needs_daily_bar() -> None:
    manifest = infer_manifest(_CODE, {"slow_period": 20, "symbol": "600000"})
    assert manifest["required"] == ["bar.daily"]
    assert manifest["historyBars"] == 60
    assert manifest["adjust"] == "none"
    assert manifest["universe"] == {"kind": "list", "symbols": ["600000"]}
    assert manifest["inferred"] is True


def test_history_window_follows_slow_period() -> None:
    assert infer_manifest(params={"slow": 80})["historyBars"] == 240
    # 慢线很小也不要低于 60：指标预热需要基本窗口
    assert infer_manifest(params={"slow": 5})["historyBars"] == 60


def test_manifest_rejects_unknown_capability() -> None:
    with pytest.raises(ManifestError) as err:
        normalize_manifest({"required": ["bar.daily", "foo.bar"]})
    assert err.value.code == "MANIFEST_INVALID"
    assert err.value.field == "required"


def test_manifest_requires_daily_bar() -> None:
    with pytest.raises(ManifestError):
        normalize_manifest({"required": ["fundamental.report"]})
    with pytest.raises(ManifestError):
        normalize_manifest({"required": []})


def test_manifest_cross_section_must_declare_universe() -> None:
    with pytest.raises(ManifestError):
        normalize_manifest({"required": ["bar.daily"], "crossSection": True})
    with pytest.raises(ManifestError):
        normalize_manifest({
            "required": ["bar.daily", "universe.cn"], "crossSection": True,
            "universe": {"kind": "auto"},
        })


def test_manifest_rejects_overlap_and_bad_adjust() -> None:
    with pytest.raises(ManifestError):
        normalize_manifest({"required": ["bar.daily"], "optional": ["bar.daily"]})
    with pytest.raises(ManifestError):
        normalize_manifest({"required": ["bar.daily"], "adjust": "qfq"})


def test_runtime_unsupported_lists_non_daily() -> None:
    assert runtime_unsupported(infer_manifest()) == []
    assert runtime_unsupported(
        {"required": ["bar.daily", "fundamental.report"]}) == ["fundamental.report"]


def test_universe_allowed_in_backtest_and_run() -> None:
    manifest = {"required": ["bar.daily", "universe.cn"], "crossSection": True}
    assert runtime_unsupported(manifest, mode="backtest") == []
    assert runtime_unsupported(manifest, mode="live") == []
    assert runtime_unsupported(manifest, mode="sim") == []
    matrix = _matrix(**{"bar.daily": "ok", "universe.cn": "ok"})
    backtest = check_manifest(manifest, matrix, mode="backtest", enabled=True)
    assert "DATA_RUNTIME_UNSUPPORTED" not in {e["code"] for e in backtest["errors"]}
    live = check_manifest(manifest, matrix, mode="live", enabled=True)
    assert "DATA_RUNTIME_UNSUPPORTED" not in {e["code"] for e in live["errors"]}
    assert live["blocked"] is False


# --- store：契约随版本 -------------------------------------------------------

@pytest.fixture()
def store(tmp_path: Path) -> StrategyStore:
    return StrategyStore(tmp_path / "strat.db")


def test_store_create_infers_and_updates_with_params(store: StrategyStore) -> None:
    s = store.create(StrategyCreate(
        name="双均线", code=_CODE, params={"slow_period": 30, "symbol": "600000"}))
    assert s.data_requirements["inferred"] is True
    assert s.data_requirements["historyBars"] == 90
    assert s.data_requirements["universe"]["symbols"] == ["600000"]

    # 改参数不改代码：推断契约要按新慢线重算，否则窗口还是旧的
    s2 = store.update(s.id, StrategyUpdate(params={"slow_period": 40}))
    assert s2 is not None
    assert s2.version == 1
    assert s2.data_requirements["historyBars"] == 120


def test_store_explicit_manifest_survives_code_change(store: StrategyStore) -> None:
    s = store.create(StrategyCreate(
        name="财务策略", code=_CODE,
        data_requirements={"required": ["bar.daily"],
                           "optional": ["fundamental.report"]}))
    assert s.data_requirements["inferred"] is False

    s2 = store.update(s.id, StrategyUpdate(code=_CODE + "\n# v2"))
    assert s2 is not None
    assert s2.version == 2
    assert s2.data_requirements["optional"] == ["fundamental.report"]

    versions = {v.version: v for v in store.list_versions(s.id)}
    assert versions[2].data_requirements["optional"] == ["fundamental.report"]


def test_store_rollback_restores_manifest(store: StrategyStore) -> None:
    s = store.create(StrategyCreate(
        name="先普通", code=_CODE, params={"slow_period": 10}))
    v1_history = s.data_requirements["historyBars"]

    s2 = store.update(s.id, StrategyUpdate(
        code=_CODE + "\n# 需要财务", params={"slow_period": 50},
        data_requirements={"required": ["bar.daily"],
                           "optional": ["fundamental.report"]}))
    assert s2 is not None and s2.data_requirements["optional"]

    rolled = store.rollback(s.id, 1)
    assert rolled is not None
    assert rolled.version == 3
    assert rolled.data_requirements["historyBars"] == v1_history
    assert rolled.data_requirements["optional"] == []


def test_store_rejects_bad_manifest_without_writing(store: StrategyStore) -> None:
    with pytest.raises(ManifestError):
        store.create(StrategyCreate(
            name="坏契约", code=_CODE,
            data_requirements={"required": ["nope.nope"]}))
    assert store.list() == []


# --- 门禁 -------------------------------------------------------------------

def test_gate_disabled_reports_missing_but_does_not_block() -> None:
    result = check_manifest(infer_manifest(), [], mode="live", enabled=False)
    assert result["ok"] is False
    assert result["blocked"] is False
    assert result["missing"] == ["bar.daily"]
    assert result["errors"][0]["code"] == "DATA_REQUIRED_MISSING"


def test_gate_enabled_blocks_missing_required() -> None:
    # 真实矩阵里 bar.daily 至少有 FQGate 这一格；未探测时状态是 unknown
    result = check_manifest(infer_manifest(), _matrix(**{"bar.daily": "absent"}),
                            mode="live", enabled=True)
    assert result["blocked"] is True
    assert "启动 FQGate" in result["errors"][0]["action"]


def test_gate_unconfigured_has_own_action() -> None:
    result = check_manifest(infer_manifest(), [], mode="live", enabled=True)
    assert "没有任何来源" in result["errors"][0]["action"]


def test_gate_passes_when_daily_available() -> None:
    result = check_manifest(infer_manifest(), _matrix(**{"bar.daily": "ok"}),
                            mode="live", enabled=True)
    assert result["ok"] is True
    assert result["blocked"] is False


def test_gate_backtest_allows_offline_sample_but_marks_degraded() -> None:
    result = check_manifest(infer_manifest(), [], mode="backtest", enabled=True)
    assert result["blocked"] is False
    assert result["ok"] is True
    assert any(w["code"] == "DATA_SAMPLE_FALLBACK" for w in result["warnings"])


def test_gate_optional_missing_is_warning_not_block() -> None:
    result = check_manifest(
        {"required": ["bar.daily"], "optional": ["fundamental.report"]},
        _matrix(**{"bar.daily": "ok"}), mode="live", enabled=True)
    assert result["blocked"] is False
    assert result["optionalMissing"] == ["fundamental.report"]
    assert result["warnings"][0]["code"] == "DATA_OPTIONAL_MISSING"


def test_gate_runtime_unsupported_blocks_even_if_source_has_it() -> None:
    result = check_manifest(
        {"required": ["bar.daily", "fundamental.report"]},
        _matrix(**{"bar.daily": "ok", "fundamental.report": "ok"}),
        mode="live", enabled=True)
    assert result["blocked"] is True
    assert any(e["code"] == "DATA_RUNTIME_UNSUPPORTED" for e in result["errors"])


def test_gate_universe_allowed_in_backtest() -> None:
    result = check_manifest(
        {"required": ["bar.daily", "universe.cn"], "crossSection": True},
        _matrix(**{"bar.daily": "ok", "universe.cn": "ok"}),
        mode="backtest", enabled=True)
    assert result["blocked"] is False
    assert not any(e["code"] == "DATA_RUNTIME_UNSUPPORTED" for e in result["errors"])


def test_gate_limit_pool_available_passes() -> None:
    result = check_manifest(
        {"required": ["bar.daily", "limit.pool"]},
        _matrix(**{"bar.daily": "ok", "limit.pool": "ok"}),
        mode="live", enabled=True)
    assert result["ok"] is True
    assert result["blocked"] is False


def test_gate_empty_derived_points_to_settings_action() -> None:
    result = check_manifest(
        {"required": ["bar.daily", "limit.pool"]},
        _matrix(**{"bar.daily": "ok", "limit.pool": "empty"}),
        mode="live", enabled=True)
    assert result["blocked"] is True
    assert any("生成涨停池" in e["action"] for e in result["errors"])


def test_gate_point_in_time_blocks() -> None:
    result = check_manifest(
        {"required": ["bar.daily"], "pointInTime": True},
        _matrix(**{"bar.daily": "ok"}), mode="backtest", enabled=True)
    assert result["blocked"] is True
    assert any(e["code"] == "DATA_PIT_UNAVAILABLE" for e in result["errors"])


def test_gate_history_beyond_runtime_window_blocks() -> None:
    result = check_manifest(
        {"required": ["bar.daily"], "historyBars": 5000},
        _matrix(**{"bar.daily": "ok"}), mode="live", enabled=True)
    assert result["blocked"] is True
    assert any(e["code"] == "DATA_RANGE_INSUFFICIENT" for e in result["errors"])


# --- 兼容壳：Bundle 与裸 K 线回测必须逐位一致 ---------------------------------

def test_backtest_bundle_matches_raw_klines() -> None:
    bars = sample_klines("USHA", "600000", 180)
    raw = run_backtest(bars, strategy="sma_cross", fast=5, slow=20)
    bundled = run_backtest(
        build_bundle(infer_manifest(), bars, source="offline_sample"),
        strategy="sma_cross", fast=5, slow=20)
    # backtrader 的全局 order ref 会跨 cerebro 递增，与数据来源无关；其余逐位一致
    def strip_ref(fills: list[dict]) -> list[dict]:
        return [{k: v for k, v in f.items() if k != "ref"} for f in fills]

    assert {k: v for k, v in bundled.items() if k != "fills"} == {
        k: v for k, v in raw.items() if k != "fills"}
    assert strip_ref(bundled["fills"]) == strip_ref(raw["fills"])
