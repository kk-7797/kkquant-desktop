"""交易日历：修正本地「节假日」集合，并给出可复用的交易日序列。

模拟盘的「运行天数」原先只按周一~周五推算，遇到春节/国庆会把假日也算成
交易日，导致「模拟满 N 个交易日」的门槛被提前满足（``can_go_live`` 的
``min_days`` 会因此虚高）。这里把真实交易日序列接到模拟盘：把区间内
「工作日但不是交易日」的日期落成本地节假日文件，天数计算据此剔除。

来源按可信度排序，与 ``data/calendar.py`` 保持一致：

1. 调用方给的本机日历快照（``store.trading_calendar_days``，可能是指数反推的）；
2. kkdate 的日历端点 ``/v1/market/calendar/trading-days``（2.0.14 起由行情中台出，
   自带 ``complete`` / ``covered_until``）；老网关若只给行式日期也能认；
3. 上证指数日线反推（指数不停牌，日期序列就是交易日）。

取不到时保持现有本地文件不变，仍按周一~周五计算——宁可多算一天让门槛晚一点，
也不因为一次网络失败把天数抹成 0。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

__all__ = [
    "CALENDAR_INDEX",
    "HOLIDAYS_FILE",
    "CalendarPayload",
    "HolidayDerivation",
    "covers_window",
    "derive_holidays",
    "derive_index_days",
    "load_holidays",
    "save_holidays",
    "normalize_calendar_day",
    "parse_calendar_dates",
    "parse_calendar_payload",
    "sync_holidays",
]

logger = logging.getLogger(__name__)

HOLIDAYS_FILE = "trading_holidays.json"

#: 反推用哪个指数：上证指数全市场开市日都在，且成分股停牌不影响它。
CALENDAR_INDEX: dict[str, tuple[str, str]] = {"CN": ("SH", "000001")}

_DATE_KEYS = ("date", "trade_date", "trading_date", "calendar_date", "day",
              "日期", "交易日期")

#: 接口常见的外层包装键：解析时逐层剥，剥到 list 或带 trading_days 的 dict 为止。
_WRAPPER_KEYS = ("records", "data", "rows", "items", "list")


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
        for key in _WRAPPER_KEYS:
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


async def derive_index_days(client: Any, begin: date | str, end: date | str, *,
                            market: str = "CN") -> list[str]:
    """按指数日线反推交易日（指数不停牌，每个开市日都有 K 线）。

    拿不到就抛：不支持日线查抛 ``RuntimeError``，请求失败原样抛出，日线为空返回
    空列表——调用方据此决定提示写法。边界：只覆盖指数有数据的区间，且排不出未来
    开市日（未来没有 K 线）。
    """
    target = CALENDAR_INDEX.get(market)
    if not target:
        raise RuntimeError(f"没有 {market} 市场的指数日线可用")
    if not hasattr(client, "klines"):
        raise RuntimeError("本地网关不支持日线查询")
    venue, code = target
    rows = await client.klines(venue, code, start_date=str(begin)[:10],
                               end_date=str(end)[:10], interval="day", adjust="none")
    lo, hi = str(begin)[:10], str(end)[:10]
    days = {str((row or {}).get("date") or "")[:10] for row in rows or []
            if isinstance(row, dict)}
    return sorted(day for day in days if len(day) == 10 and lo <= day <= hi)


#: 区间内休市日超过工作日的 2/3，一律当「日历不完整」处理，不落盘。
_MAX_HOLIDAY_RATIO = 2 / 3


@dataclass(frozen=True)
class HolidayDerivation:
    """一次「工作日 − 交易日」的结果。"""

    judged: frozenset[str]      # 日历覆盖到、且落在区间内的工作日
    holidays: frozenset[str]    # 其中不在交易日序列里的——休市日
    covered_until: str          # 这份交易日序列真正覆盖到的最后一天


@dataclass(frozen=True)
class CalendarPayload:
    """网关日历返回里能用的部分。

    ``complete`` / ``covered_until`` 是 kkdate 2.0.14 起才有的：端点会明说
    「证据覆盖到哪天、够不够」。老网关只给一串日期，这两个字段就是空的。

    ``open_days`` / ``holiday_covered_until`` / ``open_today`` 是「放假日历」上线后
    才有的：指数日线只能证明过去，放假安排才能回答「明天、下个月开不开市」。
    """

    days: frozenset[str]
    holidays: frozenset[str] = frozenset()
    complete: bool | None = None
    covered_until: str = ""
    source: str = ""
    note: str = ""
    #: 放假安排证明会开市的日子（未来为主，也可能含今天）。
    open_days: frozenset[str] = frozenset()
    #: 放假安排覆盖到哪一天。没有它，「没被列进休市」只能读成「没证据」。
    holiday_covered_until: str = ""
    #: 今天开不开市：True/False 有结论，None 表示两份证据都没盖到今天。
    open_today: bool | None = None


def parse_calendar_payload(payload: Any) -> CalendarPayload:
    """认两种形状：kkdate 的「摘要式」与老网关的「行式」。

    摘要式：``{"data": [{"trading_days": [...], "complete": true, ...}]}``
    行式：  ``{"records": [{"date": "2026-01-05"}, ...]}``

    摘要式优先。认不出就返回空集合，绝不猜一个日期——猜错会把工作日判成
    节假日，把模拟天数往下抹。
    """
    node: Any = payload
    for _ in range(4):
        if isinstance(node, dict):
            if "trading_days" in node:
                return _summary_payload(node)
            node = next(
                (node[key] for key in _WRAPPER_KEYS if node.get(key) not in (None, "", [], {})),
                None,
            )
            if node is None:
                return CalendarPayload(frozenset())
        elif isinstance(node, list):
            first = node[0] if node else None
            if isinstance(first, dict) and "trading_days" in first:
                return _summary_payload(first)
            return CalendarPayload(frozenset(parse_calendar_dates(payload)))
        else:
            break
    return CalendarPayload(frozenset())


def _summary_payload(node: dict[str, Any]) -> CalendarPayload:
    days = frozenset(
        iso for iso in (normalize_calendar_day(v) for v in node.get("trading_days") or ()) if iso)
    holidays = frozenset(
        iso for iso in (normalize_calendar_day(v) for v in node.get("holidays") or ()) if iso)
    open_days = frozenset(
        iso for iso in (normalize_calendar_day(v) for v in node.get("open_days") or ()) if iso)
    complete = node.get("complete")
    covered_until = normalize_calendar_day(node.get("covered_until"))
    official_until = normalize_calendar_day(node.get("holiday_covered_until"))
    raw_open_today = node.get("open_today")
    return CalendarPayload(
        days=days,
        holidays=holidays,
        complete=complete if isinstance(complete, bool) else None,
        covered_until=covered_until,
        source=str(node.get("source") or ""),
        note=str(node.get("note") or ""),
        open_days=open_days,
        holiday_covered_until=official_until,
        open_today=raw_open_today if isinstance(raw_open_today, bool) else None,
    )


def _weekdays(begin: date, finish: date) -> list[date]:
    out: list[date] = []
    cursor = begin
    while cursor <= finish:
        if cursor.weekday() < 5:
            out.append(cursor)
        cursor += timedelta(days=1)
    return out


def derive_holidays(days: Iterable[str], *, begin: date,
                    end: date) -> HolidayDerivation | None:
    """区间内的休市日 = 工作日 − 交易日，供所有「要节假日」的地方共用。

    两条边界缺一不可：

    1. **只判到日历真正覆盖到的最后一天**。指数反推的最后一根 K 线今天收盘前不存在，
       把「今天」判成假日会让模拟天数永远少一天，而且写进文件不会自愈；
    2. **日历疑似不完整就返回 ``None``**。区间内超过 2/3 的工作日都不是交易日，通常
       意味着这份日历只同步了几天——照它落盘会把日历抹成「只剩几天开市」，比不修正
       糟得多。

    窗口开头没有交易日不算证据不足：元旦、春节经常正好压在窗口起点上。真正「起点没
    覆盖到」的情况由调用方先用 ``covers_window`` 挡掉（见 ``apply_holiday_snapshot``）。
    """
    traded = {iso for iso in (normalize_calendar_day(v) for v in days or ()) if iso}
    if not traded:
        return None
    covered = min(date.fromisoformat(max(traded)), end)
    if covered < begin:
        return None
    judged = _weekdays(begin, covered)
    if not judged:
        return None
    found = frozenset(d.isoformat() for d in judged if d.isoformat() not in traded)
    if len(found) > len(judged) * _MAX_HOLIDAY_RATIO:
        logger.warning("交易日历疑似不完整（休市 %d / 工作日 %d），本次不修正节假日",
                       len(found), len(judged))
        return None
    return HolidayDerivation(judged=frozenset(d.isoformat() for d in judged),
                             holidays=found, covered_until=covered.isoformat())


async def sync_holidays(client: Any, account: Any, *,
                        today: date | None = None,
                        timeout: float = 4.0,
                        days: Iterable[str] | None = None) -> dict[str, Any]:
    """修正账本所属数据目录的节假日文件。

    口径与 ``_trading_days_since`` 保持一致：统计 ``started_at`` 之后（不含当天）
    到今天的工作日，其中「不在交易日序列里」的就是节假日。

    ``days`` 是调用方给的本机日历快照（可能已含指数反推）。只有它覆盖
    ``[started_at, today]`` 整段时才采用——用半截日历算节假日会把没同步到的
    工作日全判成假日，把模拟天数往下抹。任何异常都不改动现有文件，返回值只用
    于界面提示。
    """
    storage = getattr(account, "storage_path", None)
    if storage is None:
        return {"source": "local", "note": "本地账本不可用，沿用本地日历"}
    end = today or date.today()
    try:
        start = date.fromisoformat(str(getattr(account, "started_at", "") or "")[:10])
    except ValueError:
        return {"source": "local", "note": "账本缺少开始日期，沿用本地日历"}
    if start >= end:
        return {"source": "local", "note": "模拟尚未跨日，无需修正"}

    traded, source, failure, covered_until = await _resolve_traded(
        client, start, end, days, timeout)
    if not traded:
        return {"source": "local", "note": failure or "交易日历不可用，沿用本地日历"}

    # 账本的统计区间是 [started_at, today)：两端都不算，今天尤其不能判（当天 K 线还没出）。
    # 网关自带「覆盖到哪天」时以它为准：没覆盖到的那些工作日不是休市，是没证据。
    judge_end = end - timedelta(days=1)
    if covered_until:
        judge_end = min(judge_end, date.fromisoformat(covered_until))
    if judge_end < start + timedelta(days=1):
        return {"source": "local",
                "note": f"交易日历只覆盖到 {covered_until}，账本区间还没到，本次不修正"}
    derived = derive_holidays(traded, begin=start + timedelta(days=1), end=judge_end)
    if derived is None:
        if _weekdays(start + timedelta(days=1), judge_end):
            return {"source": "local", "note": "交易日历数据异常（休市占比过高），沿用本地日历"}
        return {"source": "local", "note": "区间内没有工作日，无需修正"}

    base_dir = Path(storage).parent
    # 内存里的与文件里的取并集：账本在文件写完之后才建的场景下，只看 account.holidays
    # 会把文件里已有的误判当成「不存在」，从而永远清不掉。
    old = set(getattr(account, "holidays", set()) or set()) | load_holidays(base_dir)
    # 覆盖到的区间里以日历为准，两个方向都改：既有「该休没记」，也有「记错了」。
    # 否则一次误判（比如把今天记成假日）会永远留在文件里。
    merged = (old - derived.judged) | derived.holidays
    added = len(merged - old)
    removed = len(old - merged)
    if merged != old:
        save_holidays(base_dir, merged)
        account.holidays = merged
    return {"source": source, "added": added, "removed": removed,
            "holidays": len(merged), "tradingDays": len(traded),
            "judgedUntil": derived.covered_until}


def covers_window(days: Iterable[str], start: date, end: date,
                  slack_days: int = 4) -> bool:
    """这份交易日序列是否覆盖整段区间（两端各容 4 天：今天是交易日、当日数据还没出）。

    覆盖不全就别拿来算节假日：没同步到的那些工作日会被全部判成假日，模拟天数
    往下抹，比多算几天更糟。
    """
    iso = {v for v in (normalize_calendar_day(day) for day in days or ()) if v}
    if not iso:
        return False
    lo, hi = min(iso), max(iso)
    return lo <= (start + timedelta(days=slack_days)).isoformat() \
        and hi >= (end - timedelta(days=slack_days)).isoformat()


def _join(reason: str, more: str) -> str:
    return f"{reason}；{more}" if reason else more


async def _resolve_traded(client: Any, start: date, end: date,
                          days: Iterable[str] | None,
                          timeout: float) -> tuple[set[str], str, str, str]:
    """按「快照 → 网关日历 → 指数反推」的顺序拿交易日。

    返回 ``(集合, 来源, 失败原因, 日历自称覆盖到哪天)``。每一层的失败原因都要
    留下：最后一句提示要能说明「三条路各自为什么不行」，只报最后一个错会让人
    以为日历本身坏了。
    """
    snapshot = {iso for iso in (normalize_calendar_day(v) for v in days or ()) if iso}
    if covers_window(snapshot, start, end):
        return snapshot, "snapshot", "", ""
    # 快照覆盖不全时如实说：用它算节假日会把没同步的天当作休市
    failure = "本机日历快照没覆盖整段区间" if snapshot else ""

    if client is not None and hasattr(client, "trading_days"):
        try:
            payload = await asyncio.wait_for(
                client.trading_days(start.strftime("%Y%m%d"), end.strftime("%Y%m%d")),
                timeout=timeout)
            calendar = parse_calendar_payload(payload)
            if calendar.days:
                if calendar.complete is False:
                    # 端点自己说证据不够：日期照用，但要让调用方知道覆盖到哪，
                    # 免得把「还没收盘的日子」当成休市写进节假日文件
                    logger.info("网关交易日历自报覆盖不全（covered_until=%s），按已覆盖区间计算",
                                calendar.covered_until or "?")
                return set(calendar.days), "fqgate", "", calendar.covered_until
            failure = _join(failure, calendar.note or "交易日历返回空")
        except Exception as exc:  # noqa: BLE001 - 日历是可选增强，失败继续走反推
            logger.info("网关交易日历不可用，尝试指数反推：%s", exc)
            failure = _join(failure, f"网关日历不可用（{type(exc).__name__}）")

    if client is not None:
        try:
            derived = set(await derive_index_days(client, start, end))
        except Exception as exc:  # noqa: BLE001 - 反推也失败就沿用本地口径
            derived = set()
            failure = _join(failure, f"指数日线也取不到（{type(exc).__name__}）")
        if derived:
            return derived, "index", "", ""
    return set(), "", failure or "交易日历不可用", ""
