"""dataset.load_rows 测试：CSV/JSON/Parquet/别名列/错误路径。

CSV/JSON 走 stdlib 无需额外依赖；Parquet 路径用 ``pytest.importorskip("pyarrow")``
守卫（未安装 parquet extra 时跳过）。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from quant_desk.training.dataset import DatasetError, load_rows

_COLUMNS = ["date", "open", "high", "low", "close", "volume", "amount"]


def _rows(n: int = 5) -> list[dict]:
    return [
        {
            "date": str(20250101 + i),
            "open": 10.0 + i * 0.01,
            "high": 10.2 + i * 0.01,
            "low": 9.8 + i * 0.01,
            "close": 10.0 + i * 0.01,
            "volume": 100000 + i,
            "amount": 1000000.0 + i,
        }
        for i in range(n)
    ]


def _write_csv(path, rows: list[dict], columns: list[str] | None = None) -> str:
    columns = columns or list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in columns})
    return str(path)


# --------------------------------------------------------------------------- #
# CSV                                                                          #
# --------------------------------------------------------------------------- #

def test_csv_round_trip_normalizes_keys_and_types(tmp_path) -> None:
    uri = _write_csv(tmp_path / "ds.csv", _rows())
    rows = load_rows(uri)

    assert len(rows) == 5
    first = rows[0]
    assert set(first) == set(_COLUMNS)
    assert first["date"] == "20250101"  # date 统一为字符串
    assert isinstance(first["close"], float) and first["close"] == 10.0
    assert isinstance(first["volume"], float) and first["volume"] == 100000.0


def test_csv_alias_columns_normalized(tmp_path) -> None:
    """常见列名变体（datetime/c/vol/amt）归一到规范键。"""
    rows = _rows(3)
    aliased = [
        {
            "datetime": r["date"],
            "o": r["open"],
            "h": r["high"],
            "l": r["low"],
            "c": r["close"],
            "vol": r["volume"],
            "amt": r["amount"],
        }
        for r in rows
    ]
    uri = _write_csv(
        tmp_path / "alias.csv", aliased,
        columns=["datetime", "o", "h", "l", "c", "vol", "amt"],
    )
    loaded = load_rows(uri)
    assert all(set(r) == set(_COLUMNS) for r in loaded)
    assert loaded[1]["close"] == pytest.approx(10.01)
    assert loaded[1]["volume"] == pytest.approx(100001.0)


def test_csv_ignores_unrelated_columns(tmp_path) -> None:
    rows = _rows(2)
    uri = _write_csv(tmp_path / "extra.csv", rows, columns=_COLUMNS + ["code", "name"])
    loaded = load_rows(uri)
    assert all("code" not in r and "name" not in r for r in loaded)


def test_csv_missing_close_raises_with_line_number(tmp_path) -> None:
    uri = _write_csv(
        tmp_path / "no_close.csv", _rows(3),
        columns=["date", "open", "high", "low", "volume", "amount"],
    )
    with pytest.raises(DatasetError, match="必需列 'close'"):
        load_rows(uri)


def test_csv_empty_optional_cells_become_none(tmp_path) -> None:
    """可选列空值 → None（build_dataset 对 open/high/low/volume/amount 均有兜底）。"""
    path = tmp_path / "sparse.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("date,open,high,low,close,volume,amount\n")
        fh.write("20250101,,,,10.0,,\n")  # close=10.0，其余留空
        fh.write("20250102,10.1,10.3,9.9,10.0,1000,10000\n")
    rows = load_rows(str(path))
    assert rows[0]["close"] == 10.0
    assert rows[0]["open"] is None and rows[0]["volume"] is None
    assert rows[1]["open"] == pytest.approx(10.1)


def test_csv_empty_close_cell_raises(tmp_path) -> None:
    """必需列 close 为空单元格必须报错（不允许静默变 None 流到训练阶段）。"""
    path = tmp_path / "no_close_value.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("date,open,high,low,close,volume,amount\n")
        fh.write("20250101,10.0,10.2,9.8,,1000,10000\n")
    with pytest.raises(DatasetError, match="close 列缺失或为空"):
        load_rows(str(path))


def test_csv_close_unparsable_raises(tmp_path) -> None:
    path = tmp_path / "bad.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("date,close\n20250101,abc\n")
    with pytest.raises(DatasetError, match="close 列无法解析"):
        load_rows(str(path))


def test_empty_csv_returns_empty_list(tmp_path) -> None:
    """空数据集是合法解析结果（由 worker 判空并回调失败），load_rows 不报错。"""
    path = tmp_path / "empty.csv"
    path.write_text("date,open,high,low,close,volume,amount\n", encoding="utf-8")
    assert load_rows(str(path)) == []


# --------------------------------------------------------------------------- #
# JSON                                                                         #
# --------------------------------------------------------------------------- #

def test_json_rows_load(tmp_path) -> None:
    path = tmp_path / "ds.json"
    path.write_text(json.dumps(_rows(3), ensure_ascii=False), encoding="utf-8")
    rows = load_rows(str(path))
    assert len(rows) == 3 and rows[0]["close"] == 10.0


def test_json_not_a_list_raises(tmp_path) -> None:
    path = tmp_path / "obj.json"
    path.write_text(json.dumps({"rows": []}), encoding="utf-8")
    with pytest.raises(DatasetError, match="rows 列表"):
        load_rows(str(path))


# --------------------------------------------------------------------------- #
# 错误路径                                                                      #
# --------------------------------------------------------------------------- #

def test_missing_file_raises() -> None:
    with pytest.raises(DatasetError, match="不存在"):
        load_rows("/no/such/dataset.csv")


def test_unsupported_suffix_raises(tmp_path) -> None:
    path = tmp_path / "ds.txt"
    path.write_text("date,close\n20250101,10.0\n", encoding="utf-8")
    with pytest.raises(DatasetError, match="不支持的数据集格式"):
        load_rows(str(path))


def test_empty_uri_raises() -> None:
    with pytest.raises(DatasetError, match="dataset_uri 为空"):
        load_rows("   ")


def test_file_uri_posix_absolute(tmp_path) -> None:
    """file:///abs/path → /abs/path（POSIX 绝对路径不受盘符逻辑影响）。"""
    uri = "file://" + str(_write_csv(tmp_path / "ds.csv", _rows(2))).replace("\\", "/")
    assert len(load_rows(uri)) == 2


def test_file_uri_windows_drive_letter_stripped() -> None:
    """file:///C:/x → C:/x（Windows 盘符不能被当成路径首段）。"""
    with pytest.raises(DatasetError) as exc_info:
        load_rows("file:///C:/no/such/dataset.csv")
    # Path 在 Windows 上以反斜杠渲染，用平台原生形态比对
    assert str(Path("C:/no/such/dataset.csv")) in str(exc_info.value)
    assert not str(exc_info.value).startswith("数据集文件不存在：/")


# --------------------------------------------------------------------------- #
# Parquet（可选依赖）                                                            #
# --------------------------------------------------------------------------- #

def test_parquet_round_trip(tmp_path) -> None:
    pq = pytest.importorskip("pyarrow.parquet")
    import pyarrow as pa

    rows = _rows(4)
    table = pa.table({c: [r[c] for r in rows] for c in _COLUMNS})
    path = tmp_path / "ds.parquet"
    pq.write_table(table, path)

    loaded = load_rows(str(path))
    assert len(loaded) == 4
    assert loaded[2]["close"] == pytest.approx(10.02)
    assert loaded[2]["date"] == "20250103"
