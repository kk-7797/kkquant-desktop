"""P2b 文件导入：CSV/Parquet → 列映射 → 校验 → 预览 → 落本地仓。

只做「事实数据」的搬运，不在这里把财务/板块数据投给策略；运行时投递在
P3。因此导入成功不会把能力矩阵里的 ``fundamental.report`` 直接点亮，
避免「有文件」被误读成「策略已经能用」。

设计取舍：
- 原始文件复制进 ``data_dir/imports``，数据集记原始路径与存储路径——源文件
  被移动/覆盖后仍能复现。
- 解析行按 ``payload_json`` 整行存，不拆列：财务字段、板块字段各家口径不同，
  硬拆列会让第二份文件导不进来。标准字段由 mapping 决定，未映射列原样保留。
- 单文件上限 200MB / 20 万行，防止一次误选把桌面端内存打满。
"""
from __future__ import annotations

import contextlib
import math
import re
import shutil
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .store import DataStore, canonical_symbol

__all__ = [
    "FILE_IMPORT_SPECS", "FileImportError", "FileImporter",
    "supported_import_capabilities",
]

MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_ROWS = 200_000
SAMPLE_ROWS = 5


class FileImportError(Exception):
    """带错误码的导入异常；API 层转 422，前端按 code 给中文提示。"""

    def __init__(self, code: str, message: str, *, detail: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail

    def to_detail(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.detail is not None:
            out["detail"] = self.detail
        return out


# 字段别名只用于「自动猜列」，用户显式传 mapping 时以显式值为准。
_COMMON_ALIASES: dict[str, tuple[str, ...]] = {
    "symbol": ("symbol", "code", "ticker", "ts_code", "sec_code", "security_code",
               "thscode", "股票代码", "证券代码", "代码"),
    "report_period": ("report_period", "report_date", "reportdate", "end_date",
                      "enddate", "period", "报告期", "报告日期", "截止日期", "日期"),
    "announce_date": ("announce_date", "ann_date", "announcement_date", "公告日期",
                      "披露日期"),
    "revenue": ("revenue", "total_revenue", "operating_revenue", "营业收入", "营收"),
    "net_profit": ("net_profit", "netprofit", "net_income", "归母净利润", "净利润"),
    "roe": ("roe", "return_on_equity", "净资产收益率"),
    "debt_ratio": ("debt_ratio", "debt_to_asset", "资产负债率"),
    "revenue_yoy": ("revenue_yoy", "revenue_growth", "营收同比", "营业收入同比"),
    "net_profit_yoy": ("net_profit_yoy", "profit_growth", "净利润同比"),
    "eps": ("eps", "earnings_per_share", "每股收益"),
    "sector": ("sector", "sector_id", "sector_name", "industry", "行业", "板块",
               "概念", "板块名称", "所属行业", "index_code", "index_name"),
    "as_of": ("as_of", "date", "trade_date", "effective_date", "ts",
              "日期", "生效日期", "交易日期", "交易日"),
    "weight": ("weight", "权重", "市值权重"),
    "limit_type": ("limit_type", "type", "status", "类型", "涨停类型", "状态"),
    "streak": ("streak", "limit_streak", "continue_day_cnt", "连板天数", "连板"),
    "broken": ("broken", "is_broken", "炸板", "是否炸板"),
    "name": ("name", "security_name", "stock_name", "名称", "股票名称", "证券名称"),
    "market": ("market", "exchange", "市场", "交易所"),
    "code": ("code", "stock_code", "代码"),
    "pre_close": ("pre_close", "prev_close", "previous_close", "昨收", "前收盘",
                  "除权前收盘", "除权前收盘价"),
    "cash_div": ("cash_div", "cash_dividend", "dividend", "div", "每股分红",
                 "每股现金分红", "现金分红"),
    "split_ratio": ("split_ratio", "split", "stk_div", "送转比例", "每股送转",
                    "送转股数"),
    # Fuyao / 同花顺导出字段（估值、特色盘面）
    "pe_ttm": ("pe_ttm", "peTTM", "市盈率TTM"),
    "pe_mrq": ("pe_mrq", "peMRQ"),
    "pb_mrq": ("pb_mrq", "pb", "pbMRQ"),
    "ps_ttm": ("ps_ttm", "ps", "psTTM"),
    "pcf_ttm": ("pcf_ttm", "pcfTTM"),
    "limit_up_reason": ("limit_up_reason", "reason", "涨停原因", "上榜原因"),
    "change_pct": ("change_pct", "price_change_ratio_pct", "涨跌幅"),
    "limit_up_time": ("limit_up_time", "涨停时间", "封板时间"),
    "seal_money": ("seal_money", "封单额"),
    "max_seal_money": ("max_seal_money", "最大封单额"),
    "is_st": ("is_st", "是否ST"),
    "is_new": ("is_new", "是否新股"),
    "net_buy": ("net_buy", "net_value", "净买额"),
    "net_rate": ("net_rate", "净买占比"),
    "hot_rank": ("hot_rank", "人气排名"),
    "buy_value": ("buy_value", "买入额"),
    "sell_value": ("sell_value", "卖出额"),
    "range_days": ("range_days", "上榜天数"),
    "board_type": ("board_type", "榜单类型"),
}

FILE_IMPORT_SPECS: dict[str, dict[str, Any]] = {
    "fundamental.report": {
        "label": "财务报表",
        "required": ("symbol", "report_period"),
        "optional": ("announce_date", "revenue", "net_profit", "roe",
                     "debt_ratio", "revenue_yoy", "net_profit_yoy", "eps"),
        "dateField": "report_period",
    },
    "sector.member": {
        "label": "板块/概念成分",
        "required": ("symbol", "sector"),
        "optional": ("as_of", "weight"),
        "dateField": "as_of",
    },
    "limit.pool": {
        "label": "涨停/跌停池",
        "required": ("symbol", "as_of"),
        "optional": ("limit_type", "streak", "broken", "name", "limit_up_reason",
                     "change_pct", "limit_up_time", "seal_money", "max_seal_money",
                     "is_st", "is_new"),
        "dateField": "as_of",
    },
    "valuation.history": {
        "label": "估值快照（Fuyao 导出）",
        "required": ("symbol", "as_of"),
        "optional": ("name", "pe_ttm", "pe_mrq", "pb_mrq", "ps_ttm", "pcf_ttm"),
        "dateField": "as_of",
    },
    # 同花顺龙虎榜是股票维度榜单，不含营业部席位；不冒充 lhb.detail，作为独立导入数据集留存。
    "fuyao.dragon_tiger": {
        "label": "龙虎榜榜单（同花顺股票维度）",
        "required": ("symbol", "as_of"),
        "optional": ("board_type", "name", "change_pct", "net_buy", "net_rate",
                     "hot_rank", "buy_value", "sell_value", "limit_up_reason",
                     "range_days"),
        "dateField": "as_of",
    },
    "universe.cn": {
        "label": "A 股证券目录",
        "required": ("symbol",),
        "optional": ("name", "market", "code"),
        "dateField": "",
    },
    # 复权因子的输入：除权除息事件（每股现金分红 + 送转比例 + 除权前收盘）。
    # 引擎不臆造事件，只把用户导入的这份事实换算成累计因子（见 derive_adj_factors）。
    "adj.factor": {
        "label": "除权除息（复权因子来源）",
        "required": ("symbol", "as_of"),
        "optional": ("pre_close", "cash_div", "split_ratio"),
        "dateField": "as_of",
    },
}

FIELD_LABELS = {
    "symbol": "证券代码",
    "report_period": "报告期",
    "announce_date": "公告日期",
    "revenue": "营业收入",
    "net_profit": "净利润",
    "roe": "ROE",
    "debt_ratio": "资产负债率",
    "revenue_yoy": "营收同比",
    "net_profit_yoy": "净利润同比",
    "eps": "每股收益",
    "sector": "板块",
    "as_of": "日期",
    "weight": "权重",
    "limit_type": "类型",
    "streak": "连板天数",
    "broken": "是否炸板",
    "name": "名称",
    "market": "市场",
    "code": "代码",
    "pre_close": "除权前收盘价",
    "cash_div": "每股现金分红",
    "split_ratio": "送转比例（每股送转股数）",
    "pe_ttm": "PE(TTM)",
    "pe_mrq": "PE(MRQ)",
    "pb_mrq": "PB(MRQ)",
    "ps_ttm": "PS(TTM)",
    "pcf_ttm": "PCF(TTM)",
    "limit_up_reason": "涨停/上榜原因",
    "change_pct": "涨跌幅(%)",
    "limit_up_time": "涨停时间",
    "seal_money": "封单额（元）",
    "max_seal_money": "最大封单额（元）",
    "is_st": "是否 ST",
    "is_new": "是否新股",
    "net_buy": "净买额（元）",
    "net_rate": "净买占比（小数）",
    "hot_rank": "人气排名",
    "buy_value": "买入额（元）",
    "sell_value": "卖出额（元）",
    "range_days": "上榜天数",
    "board_type": "榜单类型（all/org）",
}

_NUMERIC_TARGETS = {
    "revenue", "net_profit", "roe", "debt_ratio", "revenue_yoy",
    "net_profit_yoy", "eps", "weight", "streak",
    "pre_close", "cash_div", "split_ratio",
    "pe_ttm", "pe_mrq", "pb_mrq", "ps_ttm", "pcf_ttm", "change_pct",
    "seal_money", "max_seal_money", "net_buy", "net_rate", "hot_rank",
    "buy_value", "sell_value", "range_days",
}
_FALSY_TEXT = {"", "nan", "none", "null", "nat"}


def supported_import_capabilities() -> list[dict[str, Any]]:
    """给前端下拉：能力、中文名、必填/可选字段（含中文标签）。"""
    out = []
    for capability, spec in FILE_IMPORT_SPECS.items():
        out.append({
            "capability": capability,
            "label": spec["label"],
            "required": [{"field": f, "label": FIELD_LABELS.get(f, f)}
                         for f in spec["required"]],
            "optional": [{"field": f, "label": FIELD_LABELS.get(f, f)}
                         for f in spec["optional"]],
        })
    return out


def _norm_col(name: Any) -> str:
    return re.sub(r"[\s_\-./]+", "", str(name or "")).lower()


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    text = str(value).strip()
    return "" if text.lower() in _FALSY_TEXT else text


def _num_or_text(value: Any) -> Any:
    text = _text(value)
    if text == "":
        return None
    try:
        number = float(text.replace(",", ""))
    except ValueError:
        return text
    return int(number) if number.is_integer() else number


def _norm_date(value: Any) -> tuple[str, bool]:
    text = _text(value)
    if not text:
        return "", True
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d"), True
    text = text.replace("/", "-").strip()
    if re.fullmatch(r"\d{8}", text):
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    text = text[:10]
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return "", False
    return text, True


def _clean_symbol(value: Any) -> str:
    text = _text(value).upper().replace(" ", "").replace("_", "")
    if not text:
        return ""
    match = re.fullmatch(r"(\d{6})\.(SH|SZ|BJ)", text)
    if match:
        prefix = {"SH": "USHA", "SZ": "USZA", "BJ": "XBEI"}[match.group(2)]
        text = prefix + match.group(1)
    else:
        match = re.fullmatch(r"(SH|SZ|BJ)(\d{6})", text)
        if match:
            prefix = {"SH": "USHA", "SZ": "USZA", "BJ": "XBEI"}[match.group(1)]
            text = prefix + match.group(2)
        elif re.fullmatch(r"\d{6}\.0", text):
            text = text[:6]
    sym = canonical_symbol(text)
    if re.fullmatch(r"(USHA|USZA|USHB|USZB|XBEI)\d{6}", sym):
        return sym
    return ""


class FileImporter:
    """把一份本地文件解析成预览，再按同一份 mapping 落库。"""

    def __init__(self, store: DataStore) -> None:
        self.store = store
        self.import_dir = store.db_path.parent / "imports"

    # --- 预览 ---------------------------------------------------------------

    def preview(self, path: str, capability: str,
                mapping: dict[str, str] | None = None) -> dict[str, Any]:
        return self._analyze(path, capability, mapping)

    def import_file(self, path: str, capability: str, *,
                    name: str = "", mapping: dict[str, str] | None = None) -> dict[str, Any]:
        preview = self._analyze(path, capability, mapping)
        if not preview["ok"]:
            raise FileImportError(
                "FILE_VALIDATION_FAILED",
                "文件校验未通过，先按预览里的提示修正列映射或数据",
                detail=preview)
        source = Path(preview["path"])
        self.import_dir.mkdir(parents=True, exist_ok=True)
        dataset_id = f"ds-{uuid.uuid4().hex[:12]}"
        stored = self.import_dir / f"{dataset_id}{source.suffix.lower()}"
        shutil.copy2(source, stored)
        # 导入在 to_thread 里执行；单独开一条写连接，避免和事件循环里的
        # DataStore 共用 sqlite3.Connection（跨线程并发写同一连接不安全）。
        writer = DataStore(self.store.db_path)
        dataset: dict[str, Any] | None = None
        try:
            dataset = writer.add_file_dataset(
                capability=capability,
                name=name.strip() or source.stem,
                source_path=str(source),
                stored_path=str(stored),
                format=preview["format"],
                columns=preview["columns"],
                mapping=preview["mapping"],
                row_count=preview["validRows"],
                symbol_count=preview["symbolCount"],
                start_date=preview["startDate"],
                end_date=preview["endDate"],
                status="ready",
                error=self._error_summary(preview),
            )
            writer.add_file_records(
                dataset["id"], capability, preview["records"])
        except Exception:
            stored.unlink(missing_ok=True)
            if dataset:
                writer.delete_file_dataset(dataset["id"])
            raise
        finally:
            writer.close()
        return {
            "ok": True,
            "dataset": dataset,
            "preview": {k: v for k, v in preview.items() if k != "records"},
        }

    # --- 解析 ---------------------------------------------------------------

    def _analyze(self, path: str, capability: str,
                 mapping: dict[str, str] | None) -> dict[str, Any]:
        spec = FILE_IMPORT_SPECS.get(capability)
        if spec is None:
            raise FileImportError(
                "FILE_IMPORT_UNSUPPORTED_CAPABILITY",
                f"该能力不支持文件导入：{capability or '未指定'}；"
                f"可选：{'、'.join(FILE_IMPORT_SPECS)}")
        source = self._check_path(path)
        frame, fmt = self._read_frame(source)
        columns = [str(c).strip() for c in frame.columns]
        # 统一列名（去首尾空白），避免 CSV 表头带空格导致映射找不到
        if columns != list(frame.columns):
            frame.columns = columns
        rows = frame.to_dict("records")
        if len(rows) > MAX_ROWS:
            raise FileImportError(
                "FILE_TOO_MANY_ROWS", f"文件 {len(rows)} 行，超过单次 {MAX_ROWS} 行上限")
        resolved, map_errors = self._resolve_mapping(columns, spec, mapping)
        required = list(spec["required"])
        missing = [f for f in required if f not in resolved]
        mapping_ok = not map_errors
        date_field = spec["dateField"]
        field_errors: list[dict[str, Any]] = []
        field_errors.extend(map_errors)

        records: list[dict[str, Any]] = []
        seen: dict[str, int] = {}
        duplicates = 0
        invalid = 0
        symbols: set[str] = set()
        dates: list[str] = []
        for index, row in enumerate(rows, start=2):  # 第 1 行是表头
            payload: dict[str, Any] = {}
            for target, column in resolved.items():
                raw = row.get(column)
                if target in _NUMERIC_TARGETS:
                    payload[target] = _num_or_text(raw)
                elif target in ("report_period", "announce_date", "as_of"):
                    text, _ = _norm_date(raw)
                    payload[target] = text or _text(raw)
                else:
                    payload[target] = _text(raw)
            used = set(resolved.values())
            for column in columns:
                if column not in used:
                    payload[column] = _text(row.get(column))

            symbol = _clean_symbol(payload.get("symbol"))
            as_of, date_ok = _norm_date(payload.get(date_field)) if date_field else ("", True)
            row_error = ""
            if not symbol:
                row_error = "证券代码为空或格式不合法"
            elif missing:
                row_error = "必填字段未映射"
            elif date_field and required and not as_of and date_field in required:
                row_error = f"{FIELD_LABELS.get(date_field, date_field)}为空或格式不合法"
            elif date_field and not date_ok:
                row_error = f"{FIELD_LABELS.get(date_field, date_field)}格式不合法"
            if row_error:
                invalid += 1
                if len(field_errors) < 20:
                    field_errors.append({"row": index, "field": "row",
                                         "message": row_error})
                continue
            if as_of:
                dates.append(as_of)
            symbols.add(symbol)
            key = "|".join((symbol, as_of, str(payload.get("sector") or "")))
            if key in seen:
                duplicates += 1
            seen[key] = index
            if date_field and as_of:
                payload[date_field] = as_of
            records.append({"symbol": symbol, "asOf": as_of, "payload": payload})

        warnings: list[str] = []
        if duplicates:
            warnings.append(f"有 {duplicates} 行与前面的行重复（代码+日期+板块相同）")
        if invalid:
            warnings.append(f"跳过 {invalid} 行无效数据，详见校验错误")
        if date_field and not any(dates):
            warnings.append("整份文件没有可用日期，导入后按静态数据使用，不参与 PIT 判定")
        if rows and not records:
            field_errors.insert(0, {"row": 0, "field": "file",
                                    "message": "没有任何行通过校验"})

        ok = bool(records) and not missing and mapping_ok
        if missing:
            field_errors.insert(0, {
                "row": 0, "field": "mapping",
                "message": "缺必填列：" + "、".join(
                    FIELD_LABELS.get(f, f) for f in missing),
            })
        return {
            "ok": ok,
            "path": str(source),
            "name": source.stem,
            "capability": capability,
            "label": spec["label"],
            "format": fmt,
            "columns": columns,
            "mapping": resolved,
            "required": [
                {"field": f, "label": FIELD_LABELS.get(f, f),
                 "mapped": f in resolved} for f in required
            ],
            "optional": [
                {"field": f, "label": FIELD_LABELS.get(f, f),
                 "mapped": f in resolved} for f in spec["optional"]
            ],
            "rowCount": len(rows),
            "validRows": len(records),
            "invalidRows": invalid,
            "duplicateRows": duplicates,
            "symbolCount": len(symbols),
            "startDate": min(dates) if dates else None,
            "endDate": max(dates) if dates else None,
            "sample": [r["payload"] for r in records[:SAMPLE_ROWS]],
            "errors": field_errors[:20],
            "warnings": warnings,
            "records": records,
        }

    @staticmethod
    def _error_summary(preview: dict[str, Any]) -> str:
        parts = []
        if preview["invalidRows"]:
            parts.append(f"跳过 {preview['invalidRows']} 行无效数据")
        if preview["duplicateRows"]:
            parts.append(f"{preview['duplicateRows']} 行重复")
        return "；".join(parts)

    # --- 文件读取 -----------------------------------------------------------

    @staticmethod
    def _check_path(path: str) -> Path:
        text = str(path or "").strip().strip('"').strip("'")
        if not text:
            raise FileImportError("FILE_PATH_REQUIRED", "请填写文件路径")
        source = Path(text).expanduser()
        if not source.exists():
            raise FileImportError("FILE_NOT_FOUND", f"文件不存在：{source}")
        if not source.is_file():
            raise FileImportError("FILE_NOT_FOUND", f"不是文件：{source}")
        size = source.stat().st_size
        if size <= 0:
            raise FileImportError("FILE_EMPTY", "文件是空的")
        if size > MAX_FILE_BYTES:
            raise FileImportError(
                "FILE_TOO_LARGE",
                f"文件 {size / 1024 / 1024:.1f}MB，超过 {MAX_FILE_BYTES // 1024 // 1024}MB 上限")
        if source.suffix.lower() not in (".csv", ".txt", ".parquet"):
            raise FileImportError(
                "FILE_FORMAT_UNSUPPORTED", "只支持 CSV（.csv/.txt）与 Parquet（.parquet）")
        return source.resolve()

    @staticmethod
    def _read_frame(source: Path):
        import pandas as pd

        fmt = "parquet" if source.suffix.lower() == ".parquet" else "csv"
        if fmt == "parquet":
            try:
                frame = pd.read_parquet(source)
            except ImportError as exc:
                raise FileImportError(
                    "FILE_PARQUET_ENGINE_MISSING",
                    "读取 Parquet 需要 pyarrow：在引擎目录执行 "
                    "pip install -e .[parquet] 后重启",
                ) from exc
            except Exception as exc:  # noqa: BLE001 - 统一转成可读错误
                raise FileImportError(
                    "FILE_PARSE_FAILED", f"Parquet 解析失败：{exc}") from exc
            return frame.fillna(""), fmt

        last: Exception | None = None
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                frame = pd.read_csv(source, dtype=str, keep_default_na=False,
                                    encoding=encoding)
            except UnicodeDecodeError as exc:
                last = exc
                continue
            except Exception as exc:  # noqa: BLE001
                raise FileImportError(
                    "FILE_PARSE_FAILED", f"CSV 解析失败：{exc}") from exc
            if len(frame.columns) == 1:
                header = str(frame.columns[0])
                for sep in ("\t", ";", "|"):
                    if sep in header:
                        with contextlib.suppress(Exception):
                            frame = pd.read_csv(
                                source, dtype=str, keep_default_na=False,
                                encoding=encoding, sep=sep)
                        break
            return frame, fmt
        raise FileImportError("FILE_PARSE_FAILED", f"CSV 编码无法识别：{last}")

    @staticmethod
    def _resolve_mapping(columns: list[str], spec: dict[str, Any],
                         mapping: dict[str, str] | None) -> tuple[dict[str, str], list[dict[str, Any]]]:
        fields = list(spec["required"]) + list(spec["optional"])
        by_norm = {_norm_col(c): c for c in columns}
        resolved: dict[str, str] = {}
        errors: list[dict[str, Any]] = []
        explicit = mapping or {}
        for target in fields:
            source = explicit.get(target)
            if source:
                if source in columns:
                    resolved[target] = source
                else:
                    errors.append({
                        "row": 0, "field": target,
                        "message": f"映射的源列不存在：{source}",
                    })
                continue
            for alias in _COMMON_ALIASES.get(target, (target,)):
                column = by_norm.get(_norm_col(alias))
                if column:
                    resolved[target] = column
                    break
        unknown = [key for key in explicit if key not in fields]
        if unknown:
            errors.append({
                "row": 0, "field": "mapping",
                "message": "不认识的映射字段：" + "、".join(unknown),
            })
        return resolved, errors
