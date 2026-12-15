"""交易日历：用 FQGate 的交易日历修正本地「节假日」集合。

模拟盘的「运行天数」原先只按周一~周五推算，遇到春节/国庆会把假日也算成
交易日，导致「模拟满 N 个交易日」的门槛被提前满足。FQGate 已有
``/v1/market/calendar/trading-days`` 接口（此前只给前端查询用），这里把它
接到模拟盘：把区间内「工作日但不是交易日」的日期落成本地节假日文件，
天数计算据此剔除。

取不到日历（网关未启动/未登录/返回空）时保持现有本地文件不变，仍按
周一~周五计算——宁可多算一天让门槛晚一点，也不因为一次网络失败把天数抹成 0。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

__all__ = [
    "HOLIDAYS_FILE",
    "load_holidays",
    "save_holidays",
    "normalize_calendar_day",
    "parse_calendar_dates",
    "sync_holidays",
]

logger = logging.getLogger(__name__)

HOLIDAYS_FILE = "trading_holidays.json"

_DATE_KEYS = ("date", "trade_date", "trading_date", "calendar_date", "day",
              "日期", "交易日期")


def _normalize_date(value: Any) -> str:
    """把 ``20260101`` / ``2026-01-01`` / ``2026/01/01 00:00`` 归一成 ISO 日期。"""
    digits = re.sub(r"\D", "", str(value or ""))[:8]
    if len(digits) < 8:
        return ""
    iso = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    try:
        date.fromisoformat(iso)
    except ValueError:
        return ""
    return iso


def normalize_calendar_day(value: Any) -> str:
    """``20260101`` / ``2026-01-01`` / ``2026/01/01 00:00`` → ISO 日期；认不出返回空串。"""
    return _normalize_date(value)


def holidays_path(data_dir: str | Path) -> Path:
    return Path(data_dir) / HOLIDAYS_FILE


def load_holidays(data_dir: str | Path) -> set[str]:
    """读取本地节假日文件；缺文件/坏文件返回空集（退回周一~周五口径）。"""
    try:
        raw = json.loads(holidays_path(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if isinstance(raw, dict):
        raw = raw.get("holidays")
    if not isinstance(raw, list):
        return set()
    return {iso for iso in (_normalize_date(item) for item in raw) if iso}


def save_holidays(data_dir: str | Path, holidays: Iterable[str]) -> bool:
    """写回节假日文件；写失败只记日志（不能因为日历落盘失败阻断交易流程）。"""
    cleaned = {iso for iso in (_normalize_date(v) for v in holidays) if iso}
    path = holidays_path(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"updatedAt": datetime.now().isoformat(timespec="seconds"),
                   "holidays": sorted(cleaned)}
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning("交易日历文件写入失败：%s", exc)
        return False
    return True


def parse_calendar_dates(payload: Any) -> set[str]:
    """从网关返回里取出交易日集合；认不出的行直接丢弃。"""
    rows: Any = payload
    for _ in range(4):
        if not isinstance(rows, dict):
            break
        hit = None
        for key in ("records", "data", "rows", "items", "list"):
            value = rows.get(key)
            if value not in (None, "", [], {}):
                hit = value
                break
        if hit is None:
            break
        rows = hit
    if not isinstance(rows, list):
        return set()
    out: set[str] = set()
    for row in rows:
        if isinstance(row, dict):
            value = next(
                (row.get(key) for key in _DATE_KEYS
                 if row.get(key) not in (None, "")), None)
        else:
            value = row
        iso = _normalize_date(value)
        if iso:
            out.add(iso)
    return out


async def sync_holidays(client: Any, account: Any, *,
                        today: date | None = None,
                        timeout: float = 4.0) -> dict[str, Any]:
    """用网关交易日历修正账本所属数据目录的节假日文件。

    口径与 ``_trading_days_since`` 保持一致：统计 ``started_at`` 之后（不含当天）
    到今天的工作日，其中「不在交易日历里」的就是节假日。任何异常都不改动
    现有文件，返回值只用于界面提示。
    """
    storage = getattr(account, "storage_path", None)
    if client is None or storage is None or not hasattr(client, "trading_days"):
        return {"source": "local", "note": "交易日历不可用（未配置行情网关或本地账本）"}
    end = today or date.today()
    try:
        start = date.fromisoformat(str(getattr(account, "started_at", "") or "")[:10])
    except ValueError:
        return {"source": "local", "note": "账本缺少开始日期，沿用本地日历"}
    if start >= end:
        return {"source": "local", "note": "模拟尚未跨日，无需修正"}

    try:
        payload = await asyncio.wait_for(
            client.trading_days(start.strftime("%Y%m%d"),
                                end.strftime("%Y%m%d")),
            timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 日历是可选增强，失败沿用本地口径
        logger.info("交易日历同步失败，沿用本地日历：%s", exc)
        return {"source": "local", "note": f"交易日历读取失败：{exc}"}

    traded = parse_calendar_dates(payload)
    if not traded:
        return {"source": "local", "note": "交易日历返回空，沿用本地日历"}

    weekdays: list[date] = []
    cursor = start
    while cursor < end:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            weekdays.append(cursor)
    if not weekdays:
        return {"source": "local", "note": "区间内没有工作日，无需修正"}

    found = {d.isoformat() for d in weekdays if d.isoformat() not in traded}
    # 合理性保护：超过 2/3 的工作日都不是交易日，通常意味着网关返回不完整，
    # 此时落盘会把天数大幅抹掉，宁可放弃这次同步。
    if len(found) * 3 > len(weekdays) * 2:
        logger.warning("交易日历疑似不完整（假日 %d / 工作日 %d），已忽略本次同步",
                       len(found), len(weekdays))
        return {"source": "local", "note": "交易日历数据异常（假日占比过高），沿用本地日历"}

    old = set(getattr(account, "holidays", set()) or set())
    merged = old | found
    added = len(merged) - len(old)
    if added:
        save_holidays(Path(storage).parent, merged)
        account.holidays = merged
    return {"source": "fqgate", "added": added,
            "holidays": len(merged), "tradingDays": len(traded)}
