"""训练数据集读取（共享存储 → rows）。

``dataset_uri`` 约定（Java 侧 ``ModelTrainingJob.datasetUri``）：共享存储上的
训练数据集位置，worker 自行读取、不经 HTTP 传输。支持：

    .parquet  生产格式，需可选依赖 pyarrow（``pip install pyarrow`` / ``.[parquet]``）
    .csv      stdlib 实现，列名 date/open/high/low/close/volume/amount
    .json     rows 字典列表

返回统一为 ``list[dict]``，键与 :func:`quant_desk.ai.features.build_dataset`
期望对齐（小写 OHLCV；``close`` 硬必需，其余字段缺失时由 build_dataset 兜底）。
"""

from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

#: 硬必需列（build_dataset 直接 ``r["close"]``）
REQUIRED_KEYS = ("date", "close")
#: 规范列名（归一目标）
CANONICAL_KEYS = ("date", "open", "high", "low", "close", "volume", "amount")

#: 常见列名变体 → 规范键（大小写不敏感；覆盖英文缩写与中文列名）
_COLUMN_ALIASES = {
    "datetime": "date",
    "trade_date": "date",
    "日期": "date",
    "时间": "date",
    "o": "open",
    "开盘": "open",
    "开盘价": "open",
    "h": "high",
    "最高": "high",
    "最高价": "high",
    "l": "low",
    "最低": "low",
    "最低价": "low",
    "c": "close",
    "收盘": "close",
    "收盘价": "close",
    "vol": "volume",
    "成交量": "volume",
    "amt": "amount",
    "成交额": "amount",
}

_NUMERIC_KEYS = ("open", "high", "low", "close", "volume", "amount")
_SUPPORTED_SUFFIXES = (".parquet", ".csv", ".json")


class DatasetError(RuntimeError):
    """数据集不可用（文件缺失/格式不支持/缺少必需列/解析失败）。"""


def load_rows(uri: str) -> list[dict]:
    """从 ``uri`` 读取训练数据集，返回归一化后的 rows 列表。

    Raises
    ------
    DatasetError
        文件不存在、格式不支持、缺少必需列或解析失败。
    """
    path = _resolve_path(uri)
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        raw_rows = _read_parquet(path)
    elif suffix == ".csv":
        raw_rows = _read_csv(path)
    elif suffix == ".json":
        raw_rows = _read_json(path)
    else:
        raise DatasetError(
            f"不支持的数据集格式 {suffix!r}（支持 {'/'.join(_SUPPORTED_SUFFIXES)}）：{uri}"
        )

    rows = [_normalize_row(raw, source=uri, index=i) for i, raw in enumerate(raw_rows)]
    logger.info("已读取数据集 %s：%d 行", uri, len(rows))
    return rows


# --------------------------------------------------------------------------- #
# 内部                                                                         #
# --------------------------------------------------------------------------- #

def _resolve_path(uri: str) -> Path:
    """把 dataset_uri 解析为本地路径：支持 file:// 前缀、~ 展开。"""
    text = (uri or "").strip()
    if not text:
        raise DatasetError("dataset_uri 为空")
    if text.startswith("file://"):
        # file:///C:/x → C:/x；file:// relative → relative
        text = text[len("file://"):]
        if text.startswith("/") and len(text) > 2 and text[2] == ":":
            text = text[1:]  # Windows 盘符
    path = Path(text).expanduser()
    if not path.is_file():
        raise DatasetError(f"数据集文件不存在：{path}")
    return path


def _read_parquet(path: Path) -> list[dict]:
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise DatasetError(
            "读取 Parquet 需要可选依赖 pyarrow（pip install pyarrow，"
            "或安装 extra：pip install -e '.[parquet]'）"
        ) from exc
    try:
        return pq.read_table(path).to_pylist()
    except Exception as exc:  # noqa: BLE001 —— 统一包装为 DatasetError
        raise DatasetError(f"Parquet 解析失败：{exc}") from exc


def _read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _read_json(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatasetError(f"JSON 解析失败：{exc}") from exc
    if not isinstance(data, list):
        raise DatasetError(f"JSON 数据集应为 rows 列表，实际为 {type(data).__name__}")
    return data


def _normalize_row(raw: dict, *, source: str, index: int) -> dict:
    """列名归一到小写规范键；date 转字符串；数值列转 float。

    可选数值列缺失/空值保留为 ``None``（build_dataset 对 open/high/low/volume/amount
    均有兜底）；``close`` 缺失或不可解析时抛 :class:`DatasetError`（带行号定位）。
    """
    row: dict = {}
    for key, value in raw.items():
        if key is None:
            continue  # csv.DictReader 对多余列会补 None 键
        name = str(key).strip().lower()
        canonical = _COLUMN_ALIASES.get(name, name)
        if canonical not in CANONICAL_KEYS:
            continue  # 忽略无关列（如代码、名称），保持数据集宽松兼容
        row[canonical] = value

    for required in REQUIRED_KEYS:
        if required not in row:
            raise DatasetError(
                f"数据集缺少必需列 {required!r}（{source} 第 {index + 1} 行，"
                f"实际列：{sorted(row)}）"
            )

    # date → 字符串（20250102 / "2025-01-02" 均兼容下游）
    row["date"] = str(row["date"]).strip()

    for key in _NUMERIC_KEYS:
        if key not in row or row[key] is None:
            row[key] = None
            continue
        text = str(row[key]).strip().replace(",", "")
        if not text:
            row[key] = None
            continue
        try:
            row[key] = float(text)
        except ValueError as exc:
            if key == "close":
                raise DatasetError(
                    f"close 列无法解析为数值（{source} 第 {index + 1} 行）：{text!r}"
                ) from exc
            row[key] = None  # 可选列脏值按缺失处理，交由下游兜底

    # close 为必需列：缺失/空值/不可解析都不允许静默通过（否则训练拿到 None 才炸）
    if row["close"] is None:
        raise DatasetError(
            f"close 列缺失或为空（{source} 第 {index + 1} 行）"
        )
    return row
