"""kkquant 数据能力增量契约与 kkdate 研究数据探测（PB-19~21）。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.data.catalog import CAPABILITY_BY_ID
from quant_desk.data.probe import (
    KKDATE_RESEARCH_PROBE_CASES,
    ProbeResult,
    classify_exception,
    probe_kkdate_research,
)
from quant_desk.data.registry import (
    CAPABILITY_SCHEMA_VERSION,
    STATUS_OK,
    STATUS_THROTTLED,
    STATUS_UNSUPPORTED,
    DataRegistry,
    PROVIDER_BY_ID,
    validate_providers,
)


class ResearchClient:
    def __init__(self, providers=("fuyao_valuation", "fuyao_index", "fuyao_financial")):
        self.providers = providers

    async def capabilities(self):
        return {
            "capabilities": [
                {
                    "capability": "dataset",
                    "providers": [{"code": code} for code in self.providers],
                }
            ],
            "datasets": [
                {"dataset_id": "valuation_snapshot"},
                {"dataset_id": "index_catalog"},
                {"dataset_id": "index_constituents"},
                {"dataset_id": "financial_statement"},
                {"dataset_id": "financial_indicator"},
            ],
        }


class ThrottledClient:
    async def capabilities(self):
        raise RuntimeError("kkdate HTTP 200：4001 每日调用次数已达上限（日限，retryable=false）")


class ShortThrottleClient:
    async def capabilities(self):
        raise RuntimeError("kkdate HTTP 200：4001 短时限频（可退避重试）")


@pytest.mark.asyncio
async def test_kkdate_research_probe_reports_declared_sources():
    assert [c[0] for c in KKDATE_RESEARCH_PROBE_CASES] == ["PB-19", "PB-20", "PB-21"]
    results = await probe_kkdate_research(ResearchClient())
    assert [r.capability for r in results] == [
        "valuation.history", "sector.member", "fundamental.report",
    ]
    assert all(r.status == STATUS_OK for r in results)
    assert all(r.provider == "kkdate_research" for r in results)


@pytest.mark.asyncio
async def test_kkdate_research_probe_marks_unregistered_fuyao_unsupported():
    results = await probe_kkdate_research(ResearchClient(providers=()))
    assert all(r.status == STATUS_UNSUPPORTED for r in results)
    assert all("未注册" in r.error_msg for r in results)


@pytest.mark.asyncio
async def test_kkdate_research_probe_distinguishes_day_and_short_throttle():
    day = await probe_kkdate_research(ThrottledClient())
    assert all(r.status == STATUS_THROTTLED for r in day)
    assert all(r.retryable is False for r in day)
    assert all(r.as_dict()["retryable"] is False for r in day)

    short = await probe_kkdate_research(ShortThrottleClient())
    assert all(r.status == STATUS_THROTTLED for r in short)
    assert all(r.retryable is True for r in short)


def test_throttled_classification_and_unsupported_501():
    status, err = classify_exception(RuntimeError("kkdate HTTP 501：DATA_SOURCE_UNSUPPORTED 未接入"))
    assert (status, err) == (STATUS_UNSUPPORTED, "unsupported")
    status, err = classify_exception(RuntimeError("kkdate HTTP 429 too many requests"))
    assert (status, err) == (STATUS_THROTTLED, "throttled")


def test_matrix_exposes_incremental_contract_and_throttled_summary(tmp_path: Path):
    assert validate_providers() == []
    reg = DataRegistry(tmp_path / "quant_desk.sqlite3")
    try:
        reg.save_results("kkdate_research", [
            ProbeResult("PB-19", "valuation.history", "kkdate_research",
                        STATUS_OK, 12, detail="已注册 fuyao_valuation"),
            ProbeResult("PB-20", "sector.member", "kkdate_research",
                        STATUS_THROTTLED, 8, error_class="throttled",
                        error_msg="日限，retryable=false", retryable=False),
            ProbeResult("PB-21", "fundamental.report", "kkdate_research",
                        STATUS_UNSUPPORTED, 5, error_class="unsupported",
                        error_msg="kkdate 未注册 fuyao_financial"),
        ])
        matrix = {item["id"]: item for item in reg.matrix()}
        for item in matrix.values():
            assert item["schemaVersion"] == CAPABILITY_SCHEMA_VERSION
            assert "source" in item and "asOf" in item
            assert "unit" in item and "limits" in item
            assert "probeStatus" in item and "degradedReason" in item
            assert "deliverable" in item

        val = matrix["valuation.history"]
        assert val["status"] == STATUS_OK
        assert val["source"] == "kkdate_research"
        assert val["probeStatus"] == STATUS_OK
        assert val["deliverable"] is False
        assert "valuation.history" not in ("bar.daily", "limit.pool", "profile.security")

        sec = matrix["sector.member"]
        assert sec["status"] == STATUS_THROTTLED
        assert sec["degradedReason"]
        cell = next(p for p in sec["providers"] if p["id"] == "kkdate_research")
        assert cell["status"] == STATUS_THROTTLED

        summary = reg.summary()
        assert summary["throttled"] >= 1
    finally:
        reg.close()


def test_fuyao_export_import_specs_validate_and_keep_failed_import_out(tmp_path: Path):
    from quant_desk.data.importer import FileImporter, FileImportError
    from quant_desk.data.store import DataStore

    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        importer = FileImporter(store)
        csv_path = tmp_path / "valuation.csv"
        csv_path.write_text(
            "thscode,name,pe_ttm,pb_mrq,ts\n"
            "600519.SH,贵州茅台,,8.1,2026-12-18T15:00:00+08:00\n",
            encoding="utf-8-sig",
        )
        preview = importer.preview(str(csv_path), "valuation.history")
        assert preview["ok"] is True
        assert preview["validRows"] == 1
        result = importer.import_file(str(csv_path), "valuation.history", name="估值快照")
        assert result["dataset"]["rowCount"] == 1
        assert result["preview"]["startDate"] == "2026-12-18"

        bad = tmp_path / "bad.csv"
        bad.write_text("thscode,pe_ttm\n600519.SH,12\n", encoding="utf-8-sig")
        with pytest.raises(FileImportError) as exc:
            importer.import_file(str(bad), "valuation.history")
        assert exc.value.code == "FILE_VALIDATION_FAILED"
        # 失败导入不能落空数据集
        assert len(store.file_datasets()) == 1

        lhb = tmp_path / "lhb.csv"
        lhb.write_text(
            "thscode,name,board_type,trade_date,net_value,net_rate,range_days\n"
            "600519.SH,贵州茅台,all,2026-12-18,1234.5,0.05,1\n",
            encoding="utf-8-sig",
        )
        lhb_preview = importer.preview(str(lhb), "fuyao.dragon_tiger")
        assert lhb_preview["ok"] is True
        assert lhb_preview["sample"][0]["net_buy"] == 1234.5
    finally:
        store.close()


def test_runtime_whitelist_does_not_include_new_research_sources():
    from quant_desk.data.manifest import (
        BACKTEST_RUNTIME_CAPABILITIES,
        RUNTIME_CAPABILITIES,
        SIM_LIVE_RUNTIME_CAPABILITIES,
    )
    for cap in ("valuation.history", "sector.member", "fundamental.report", "lhb.detail"):
        assert cap not in RUNTIME_CAPABILITIES
        assert cap not in BACKTEST_RUNTIME_CAPABILITIES
        if cap != "sector.member":
            assert cap not in SIM_LIVE_RUNTIME_CAPABILITIES
    # lhb.detail 仍未对齐营业部席位字段，保持「后续」占位
    assert CAPABILITY_BY_ID["lhb.detail"].planned is True
    assert "kkdate_research" in PROVIDER_BY_ID