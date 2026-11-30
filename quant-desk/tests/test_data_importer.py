"""P2b 文件导入：列映射、校验、预览、落库与删除。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.data.importer import FileImporter, FileImportError
from quant_desk.data.store import DataStore


@pytest.fixture()
def store(tmp_path: Path):
    item = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        yield item
    finally:
        item.close()


def _csv(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8-sig")
    return path


def test_preview_fundamental_auto_mapping(store, tmp_path: Path) -> None:
    path = _csv(tmp_path, "fund.csv",
                "证券代码,报告期,营业收入,净利润,ROE\n"
                "600519,2025-09-30,1000.5,500.2,21.3\n"
                "000001.SZ,20250930,800,300,10.1\n")
    preview = FileImporter(store).preview(str(path), "fundamental.report")
    assert preview["ok"] is True
    assert preview["format"] == "csv"
    assert preview["mapping"]["symbol"] == "证券代码"
    assert preview["mapping"]["report_period"] == "报告期"
    assert preview["validRows"] == 2
    assert preview["symbolCount"] == 2
    assert preview["startDate"] == "2025-09-30"
    assert preview["sample"][0]["symbol"] == "600519"
    assert preview["sample"][0]["revenue"] == 1000.5


def test_preview_reports_missing_required_and_bad_rows(store, tmp_path: Path) -> None:
    path = _csv(tmp_path, "fund.csv", "证券代码,营业收入\n600519,100\n")
    preview = FileImporter(store).preview(str(path), "fundamental.report")
    assert preview["ok"] is False
    assert preview["validRows"] == 0
    assert "报告期" in preview["errors"][0]["message"]

    path2 = _csv(tmp_path, "fund2.csv",
                 "证券代码,报告期,净利润\n"
                 "BAD,2025-09-30,1\n"
                 "600519,不是日期,2\n")
    preview2 = FileImporter(store).preview(str(path2), "fundamental.report")
    assert preview2["ok"] is False
    assert preview2["invalidRows"] == 2


def test_import_writes_dataset_records_and_copies_file(store, tmp_path: Path) -> None:
    path = _csv(tmp_path, "sector.csv",
                "板块,证券代码,日期,权重\n"
                "白酒,600519,2025-09-30,0.12\n"
                "白酒,000858,2025-09-30,0.08\n")
    result = FileImporter(store).import_file(str(path), "sector.member")
    dataset = result["dataset"]
    assert dataset["capability"] == "sector.member"
    assert dataset["rowCount"] == 2
    assert dataset["mapping"]["sector"] == "板块"
    assert dataset["startDate"] == "2025-09-30"
    assert (store.db_path.parent / "imports").is_dir()

    records = store.file_records(dataset["id"])
    assert [r["symbol"] for r in records] == ["USHA600519", "USZA000858"]
    assert records[0]["payload"]["sector"] == "白酒"
    assert store.file_summary()["datasets"] == 1

    stored = store.delete_file_dataset(dataset["id"])
    assert stored and Path(stored).exists()  # 磁盘文件由 API 层清理
    assert store.file_dataset(dataset["id"]) is None
    assert store.file_records(dataset["id"]) == []


def test_duplicate_rows_are_warned_not_blocked(store, tmp_path: Path) -> None:
    path = _csv(tmp_path, "limit.csv",
                "代码,日期,类型\n600519,2025-09-30,涨停\n600519,2025-09-30,涨停\n")
    preview = FileImporter(store).preview(str(path), "limit.pool")
    assert preview["ok"] is True
    assert preview["validRows"] == 2
    assert preview["duplicateRows"] == 1
    assert any("重复" in w for w in preview["warnings"])


def test_unsupported_format_and_missing_path(store, tmp_path: Path) -> None:
    importer = FileImporter(store)
    with pytest.raises(FileImportError) as missing:
        importer.preview(str(tmp_path / "none.csv"), "fundamental.report")
    assert missing.value.code == "FILE_NOT_FOUND"

    text = _csv(tmp_path, "x.txt", "a,b\n1,2\n")
    assert importer.preview(str(text), "universe.cn")["format"] == "csv"

    xlsx = tmp_path / "x.xlsx"
    xlsx.write_bytes(b"x")
    with pytest.raises(FileImportError) as bad:
        importer.preview(str(xlsx), "universe.cn")
    assert bad.value.code == "FILE_FORMAT_UNSUPPORTED"


def test_explicit_mapping_overrides_alias(store, tmp_path: Path) -> None:
    path = _csv(tmp_path, "u.csv", "ticker,名称\n600519,贵州茅台\n")
    preview = FileImporter(store).preview(
        str(path), "universe.cn", {"symbol": "ticker", "name": "名称"})
    assert preview["ok"] is True
    assert preview["mapping"] == {"symbol": "ticker", "name": "名称"}
    assert preview["sample"][0]["name"] == "贵州茅台"


def test_parquet_roundtrip(store, tmp_path: Path) -> None:
    pytest.importorskip("pyarrow")
    pd = pytest.importorskip("pandas")
    path = tmp_path / "sector.parquet"
    frame = pd.DataFrame({
        "证券代码": ["600519", "000858"],
        "板块": ["白酒", "白酒"],
        "日期": ["2025-09-30", "2025-09-30"],
        "权重": [0.12, 0.08],
    })
    frame.to_parquet(path, index=False)
    preview = FileImporter(store).preview(str(path), "sector.member")
    assert preview["ok"] is True
    assert preview["format"] == "parquet"
    assert preview["validRows"] == 2
    assert preview["sample"][0]["weight"] == 0.12
