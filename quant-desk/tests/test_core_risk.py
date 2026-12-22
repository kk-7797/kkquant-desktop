"""风险纯计算面（S3 / B4）：持仓归一 / 行情贴合 / 三指标 / 平仓规则。

inproc 是本进程直接算；http 是持仓与行情快照送进 kkcore、由内核同侧算完。
同一份持仓、同一批现价、同一个时点，两边必须逐字段一致。
"""
from __future__ import annotations

import asyncio
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from quant_desk import core
from quant_desk.config import Settings
from quant_desk.kkcore.bootstrap import Kernel, default_registry

# 券商式返回：带信封、代码带市场前缀，且故意让第二只缺报价（覆盖成本价兜底）
POSITIONS = {
    "data": {
        "positions": [
            {"symbol": "USHA600519", "qty": 100, "avg_cost": 1500.0,
             "prev_close": 1550.0},
            {"symbol": "USHA000001", "qty": 1000, "avg_cost": 10.0,
             "prev_close": 9.8},
        ]
    }
}

QUOTES = [
    {"symbol": "600519", "price": 1600.0, "prev_close": 1550.0},
    {"symbol": "601318", "price": 50.0, "prev_close": 49.0},
]

NOW = datetime(2026, 1, 5, 9, 30)

RISK_SUMMARY = {"daily_cap": 100000.0, "used_value": 25000.0, "orders": 3}


class _KernelThread:
    """在独立线程里跑 kkcore 的事件循环，模拟真实的独立进程边界。"""

    def __init__(self, kernel: Kernel) -> None:
        self.registry = default_registry(kernel)
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def call(self, handle: str, method: str, *args, **kwargs):
        future = asyncio.run_coroutine_threadsafe(
            self.registry.invoke(handle, method, list(args), dict(kwargs)),
            self.loop)
        return future.result(timeout=30)

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=5)


def test_registry_exposes_risk(tmp_path: Path) -> None:
    """内核侧句柄要能单独打开：归一化与三指标都在这里算。"""
    registry = default_registry(Kernel(Settings(data_dir=tmp_path)))
    assert "risk" in registry.names()
    registry.open("risk")

    rows = asyncio.run(registry.invoke("risk", "positions", [POSITIONS], {}))
    assert [row["symbol"] for row in rows] == ["USHA600519", "USHA000001"]
    assert rows[0]["avg_cost"] == 1500.0

    overview = asyncio.run(registry.invoke(
        "risk", "overview", [rows, QUOTES],
        {"source": "live", "quotes_online": True,
         "risk_summary": RISK_SUMMARY, "now": NOW.isoformat()}))
    assert overview["position_count"] == 2
    assert overview["concentration"]["max_symbol"] == "USHA600519"
    # 只有一只贴上了现价与昨收 → 明确标注覆盖率，不拿成本价冒充实时盈亏
    assert overview["today_pnl"]["covered"] == 1
    assert overview["today_pnl"]["total"] == 2
    assert overview["daily_quota"]["remaining"] == 75000.0


async def test_remote_risk_matches_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    local = core.make_risk_service()
    local_rows = await local.positions(POSITIONS)
    expected = await local.overview(
        local_rows, QUOTES, source="live", quotes_online=True,
        risk_summary=RISK_SUMMARY, extras={"channel": "kktrade"}, now=NOW)
    assert local_rows[0].symbol == "USHA600519"

    kernel = Kernel(Settings(data_dir=tmp_path))
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)
    remote = core.make_risk_service()
    try:
        remote_rows = await remote.positions(POSITIONS)
        actual = await remote.overview(
            remote_rows, QUOTES, source="live", quotes_online=True,
            risk_summary=RISK_SUMMARY, extras={"channel": "kktrade"}, now=NOW)
    finally:
        kernel_thread.close()

    assert actual == expected
    assert actual["channel"] == "kktrade"
    assert actual["concentration"]["basis"] == "cost"


async def test_remote_merge_rules_and_decide_match_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """规则合并与批量判定在内核：默认阈值、优先级、命中口径两边必须一致。

    本机风控执行壳（clients.risk_control）只送持仓现场与用户配置，自己不含阈值。
    """
    raw = [{"type": "STOP_LOSS", "params": {"stop_loss_pct": 0.05}}]
    rows = [{"symbol": "600519", "qty": 100, "avg_cost": 100.0, "last_price": 90.0,
             "highest_price": 100.0, "holding_minutes": 60},
            {"symbol": "000001", "qty": 100, "avg_cost": 10.0, "last_price": 10.5,
             "highest_price": 10.5, "holding_minutes": 60}]
    stamp = "2026-01-05T09:30:00"

    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    local = core.make_risk_service()
    expected_rules = await local.merge_rules(raw)
    expected = await local.decide(rows, expected_rules, now=stamp)

    kernel = Kernel(Settings(data_dir=tmp_path))
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)
    remote = core.make_risk_service()
    try:
        actual_rules = await remote.merge_rules(raw)
        actual = await remote.decide(rows, actual_rules, now=stamp)
    finally:
        kernel_thread.close()

    assert actual_rules == expected_rules
    assert actual == expected
    # 用户把硬止损改成 5%：亏 10% 要命中；没亏的那只不该被顺手卖出
    assert expected[0]["rule"] == "STOP_LOSS"
    assert expected[1]["reason"] == ""
    assert len(expected_rules) == 6


async def test_remote_evaluate_rule_matches_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """平仓规则判定：命中原因要逐字一致，未命中两边都是空串。"""
    rule = {"type": "STOP_LOSS", "params": {"stop_loss_pct": 0.08}}
    kwargs: dict[str, Any] = {
        "avg_cost": 100.0, "last_price": 90.0, "qty": 500}

    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    local = core.make_risk_service()
    expected = await local.evaluate_rule(rule, **kwargs)

    kernel = Kernel(Settings(data_dir=tmp_path))
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)
    remote = core.make_risk_service()
    try:
        actual = await remote.evaluate_rule(rule, **kwargs)
        # 未命中：持仓超时规则拿不到持仓时长，两边都应返回空串
        miss = await remote.evaluate_rule(
            {"type": "MAX_HOLDING_TIME"}, avg_cost=100.0, last_price=110.0, qty=100)
        # 尾盘平仓依赖时点：跨界的是 ISO 字符串，内核要能还原成 datetime
        eod = await remote.evaluate_rule(
            {"type": "EOD_CLOSE", "params": {"eod_close_time": "14:55"}},
            avg_cost=100.0, last_price=101.0, qty=100,
            now=datetime(2026, 1, 5, 15, 0))
    finally:
        kernel_thread.close()

    assert expected.startswith("触发硬止损")
    assert actual == expected
    assert miss == ""
    assert eod.startswith("触发尾盘平仓")
