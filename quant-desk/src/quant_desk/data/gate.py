"""数据门禁：回测/启动前做一次「契约 × 能力矩阵」体检。

原则：**只报告事实，不猜**。门禁关闭时仍返回完整体检结果（界面可以提示），
但 ``ok`` 只表示「必需数据齐」，调用方是否拦截由 ``gateEnabled`` 决定。
门禁开启时，任何必需能力缺失都必须 fail-closed，并给出可执行动作。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .catalog import CAPABILITY_BY_ID
from .manifest import MAX_RUNTIME_BARS, runtime_unsupported
from .registry import STATUS_DEGRADED, STATUS_LABELS, STATUS_OK

__all__ = ["check_manifest", "gate_enabled"]

_AVAILABLE = (STATUS_OK, STATUS_DEGRADED)
_DERIVED = ("limit.pool", "profile.security")

_ACTIONS = {
    "absent": "启动 FQGate（本机 127.0.0.1:17281）后重新探测",
    "auth": "在 FQGate 完成登录/续期后重新探测",
    "unsupported": "该来源不支持此能力：把策略里的它降为 optional，或改用本地文件导入（P2）",
    "timeout": "FQGate 无响应：检查进程与端口后重新探测",
    "empty": "来源连上了但没数据：确认标的/日期范围，稍后重试",
    "error": "来源报错：查看「设置 → 数据能力」里的错误详情",
    "unknown": "尚未探测：到「设置 → 数据能力」点一次刷新",
    "unconfigured": "当前没有任何来源提供该能力，需要先接入数据源",
    "planned": "该来源还在规划中（P2/P3），当前不可用",
}


def gate_enabled(settings: Any) -> bool:
    """门禁开关：默认关，避免升级即拦住存量策略。

    支持 ``QD_DATA_GATE=1`` 或 ``settings.data.gate``（后者给设置页留口）。
    """
    data = getattr(settings, "data", None)
    return bool(getattr(data, "gate", False)) if data is not None else False


def _cap_statuses(matrix: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item.get("id")): item for item in matrix}


def _provider_names(item: dict[str, Any], statuses: tuple[str, ...]) -> list[str]:
    return [str(p.get("label") or p.get("id")) for p in item.get("providers") or []
            if str(p.get("status")) in statuses]


def check_manifest(manifest: dict[str, Any], matrix: list[dict[str, Any]], *,
                   mode: str = "backtest", enabled: bool = False,
                   strategy_id: str = "", version: int = 0,
                   quality_events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """体检一份契约。

    :param mode: ``backtest`` / ``sim`` / ``live``
    :param matrix: ``DataRegistry.matrix()`` 的返回（调用方负责取，便于注入测试）
    :param quality_events: 可选，最近的本地质量事件；用于把「缓存与来源不一致」
        从一条日志升级成门禁里看得见的 ``DATA_INCONSISTENT`` 告警。
    """
    mode = str(mode or "backtest").strip().lower()
    if mode not in ("backtest", "sim", "live"):
        raise ValueError(f"未知运行模式：{mode}")
    index = _cap_statuses(matrix)
    required = [str(c) for c in (manifest or {}).get("required") or []]
    optional = [str(c) for c in (manifest or {}).get("optional") or []]

    checks: list[dict[str, Any]] = []
    missing: list[str] = []
    optional_missing: list[str] = []
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def add_check(cap_id: str, *, is_required: bool) -> None:
        cap = CAPABILITY_BY_ID.get(cap_id)
        item = index.get(cap_id) or {}
        status = str(item.get("status") or "unconfigured")
        # 日线在回测里允许走离线样例/本地缓存：这是现有产品行为，
        # 不能在 P1 把断网回测一刀切死；但不能说它「可用」，所以记成降级。
        sample_allowed = (cap_id == "bar.daily" and mode == "backtest")
        ok = status in _AVAILABLE or sample_allowed
        if not ok:
            (missing if is_required else optional_missing).append(cap_id)
            action = _ACTIONS.get(status, "检查数据来源后重试")
            if status == "empty" and cap_id in _DERIVED:
                action = ("到「设置 → 本地数据仓」生成"
                          + ("涨停池" if cap_id == "limit.pool" else "证券画像")
                          + "后重试")
            message = (
                f"{cap.label if cap else cap_id}（{cap_id}）当前"
                f"「{STATUS_LABELS.get(status, status)}」"
            )
            if is_required:
                errors.append({
                    "code": "DATA_REQUIRED_MISSING",
                    "capability": cap_id,
                    "status": status,
                    "message": message,
                    "action": action,
                })
            else:
                warnings.append({
                    "code": "DATA_OPTIONAL_MISSING",
                    "capability": cap_id,
                    "status": status,
                    "message": f"{message}；该能力声明为可选，结果可能降级",
                    "action": action,
                })
        elif sample_allowed and status not in _AVAILABLE:
            warnings.append({
                "code": "DATA_SAMPLE_FALLBACK",
                "capability": cap_id,
                "status": status,
                "message": "回测取不到实时日线，将使用离线样例/本地缓存（非真实行情）",
                "action": "要真实行情请先启动 FQGate 再回测",
            })
        checks.append({
            "capability": cap_id,
            "label": (cap.label if cap else cap_id),
            "required": is_required,
            "status": status,
            "statusLabel": STATUS_LABELS.get(status, status),
            "ok": ok,
            "providers": [
                {"id": p.get("id"), "label": p.get("label"),
                 "status": p.get("status"),
                 "statusLabel": p.get("statusLabel")}
                for p in item.get("providers") or []
            ],
            "availableFrom": _provider_names(item, _AVAILABLE),
            "message": "" if ok else (
                f"{cap.label if cap else cap_id}当前不可用"
                f"（{STATUS_LABELS.get(status, status)}）"),
        })

    for cap_id in required:
        add_check(cap_id, is_required=True)
    for cap_id in optional:
        add_check(cap_id, is_required=False)

    # 运行时投递不了的能力：即使网关有，也不能装作能跑。
    unsupported = runtime_unsupported(manifest, mode=mode)
    if unsupported:
        runtime_name = "回测" if mode == "backtest" else "模拟/实盘"
        errors.append({
            "code": "DATA_RUNTIME_UNSUPPORTED",
            "capability": unsupported[0],
            "status": "unsupported",
            "message": (f"当前{runtime_name}运行时只投递日线、涨停池和证券画像"
                        + ("（回测额外支持本地 A 股目录横截面）" if mode == "backtest" else "")
                        + "，无法提供：" + "、".join(unsupported)),
            "action": "把这些能力改为 optional，或等后续运行时投递扩展后再启用",
        })
        missing.extend(c for c in unsupported if c not in missing)

    if bool((manifest or {}).get("pointInTime")):
        errors.append({
            "code": "DATA_PIT_UNAVAILABLE",
            "capability": (required[0] if required else ""),
            "status": "unsupported",
            "message": "策略要求 point-in-time 时点数据，当前所有来源都不提供历史时点版本",
            "action": "关闭 pointInTime，或改用已落库的历史快照（P3）",
        })

    history_bars = int((manifest or {}).get("historyBars") or 0)
    if history_bars > MAX_RUNTIME_BARS:
        errors.append({
            "code": "DATA_RANGE_INSUFFICIENT",
            "capability": "bar.daily",
            "status": "degraded",
            "message": (f"契约要求 {history_bars} 根历史日线，"
                        f"当前运行窗口上限 {MAX_RUNTIME_BARS} 根"),
            "action": f"把 historyBars 调到 {MAX_RUNTIME_BARS} 以内，或改用回测验证长周期",
        })

    adjust = str((manifest or {}).get("adjust") or "none")
    if adjust != "none":
        warnings.append({
            "code": "DATA_ADJUST_UNVERIFIED",
            "capability": "bar.daily",
            "status": "degraded",
            "message": f"复权口径请求为 {adjust}，但来源是否按该口径返回尚未验证",
            "action": "先用 none 跑通，再在「数据能力」核对复权支持后切换",
        })

    # 本地缓存与来源在抽样日不一致：数据能跑但数字不可信，门禁里必须可见。
    inconsistent = [e for e in (quality_events or [])
                    if str(e.get("kind") or "") == "inconsistent"]
    if inconsistent:
        latest = inconsistent[0]
        warnings.append({
            "code": "DATA_INCONSISTENT",
            "capability": "bar.daily",
            "status": "degraded",
            "message": (f"本地缓存在 {len(inconsistent)} 次同步中与来源不一致"
                        f"（最近 {latest.get('asOf') or latest.get('createdAt') or '未知日期'}，"
                        f"{latest.get('symbol') or '标的未知'}）"),
            "action": "先重新同步该标的，确认复权口径一致后再跑；数字不可信时不要用于实盘",
        })

    blocked = bool(errors and enabled)
    ok = not missing and not errors
    if errors:
        summary = "；".join(e["message"] for e in errors)
    elif warnings:
        summary = "；".join(w["message"] for w in warnings)
    else:
        summary = "必需数据可用" if required else "没有声明数据需求"
    return {
        "strategyId": strategy_id,
        "version": version,
        "mode": mode,
        "gateEnabled": enabled,
        "ok": ok,
        "blocked": blocked,
        "manifest": manifest,
        "checks": checks,
        "missing": list(dict.fromkeys(missing)),
        "optionalMissing": list(dict.fromkeys(optional_missing)),
        "errors": errors,
        "warnings": warnings,
        "summary": summary,
        "checkedAt": datetime.now().isoformat(timespec="seconds"),
    }
