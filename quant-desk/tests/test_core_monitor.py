from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quant_desk import core  # noqa: E402
from quant_desk.config import Settings  # noqa: E402
from quant_desk.kkcore.bootstrap import Kernel, default_registry  # noqa: E402
from quant_desk.monitor import (  # noqa: E402
    MarketSnapshot,
    MonitorService,
    QuoteData,
    Rule,
    snapshot_from_dict,
)


def _kernel(tmp_path: Path) -> Kernel:
    return Kernel(Settings(data_dir=tmp_path))


def _rule() -> Rule:
    return Rule(id="rule-drop", type="price_drop_pct", target="600519",
                params={"pct": 3.0}, cooldown_secs=0, daily_limit=10)


def _snapshot() -> dict:
    return {
        "quotes": {"600519": {"symbol": "600519", "price": 9.0, "prev_close": 10.0}},
        "market_online": True,
        "trader_online": True,
    }


async def _collector() -> MarketSnapshot:
    return MarketSnapshot(
        quotes={"600519": QuoteData("600519", 9.0, 10.0)},
        market_online=True, trader_online=True)


def _rules_on_disk(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [row["id"] for row in payload["rules"]]


def test_snapshot_from_dict_restores_quotes() -> None:
    snap = snapshot_from_dict(_snapshot())
    assert isinstance(snap.quotes["600519"], QuoteData)
    assert snap.quotes["600519"].price == 9.0
    assert snapshot_from_dict(None).quotes == {}


def test_kernel_monitor_rule_ledger(tmp_path: Path) -> None:
    service = _kernel(tmp_path).monitor()
    ids = [rule.id for rule in service.list_rules()]
    # 通道掉线 / 额度耗尽两条 P0 开箱即用
    assert "rule-default-system-degraded" in ids
    assert "rule-default-risk-cap-usage" in ids

    service.add_rule(_rule())
    assert "rule-drop" in _rules_on_disk(tmp_path / "monitor_rules.json")
    assert service.get_rule("rule-drop").target == "600519"
    assert isinstance(service.stats("rule-drop", "600519"), dict)
    assert service.get_rule("rule-missing") is None

    # 止损规则按标的自动补齐，标的消失后停用（不删）
    changed = service.sync_stop_loss({"600000": 9.5})
    assert [rule.id for rule in changed] == ["rule-stop-600000"]
    assert "rule-stop-600000" in _rules_on_disk(tmp_path / "monitor_rules.json")
    service.sync_stop_loss({})
    assert service.get_rule("rule-stop-600000").enabled is False

    service.remove_rule("rule-drop")
    assert "rule-drop" not in _rules_on_disk(tmp_path / "monitor_rules.json")
    # 重新打开服务时以文件为准
    assert "rule-drop" not in [r.id for r in _kernel(tmp_path).monitor().list_rules()]


def test_registry_monitor_evaluates_snapshot(tmp_path: Path) -> None:
    kernel = _kernel(tmp_path)
    kernel.monitor().add_rule(_rule())
    registry = default_registry(kernel)
    assert "monitor" in registry.names()
    registry.open("monitor")

    rows = asyncio.run(registry.invoke("monitor", "evaluate", [_snapshot()], {}))
    assert len(rows) == 1
    row = rows[0]
    assert row["rule_id"] == "rule-drop"
    assert row["level"] == "P1"
    assert "600519" in row["message"]
    # 告警落在建议台账（持有库的那一侧）
    alerts = asyncio.run(kernel.advice().list_alerts())
    assert [alert.id for alert in alerts] == [row["alert_id"]]

    # 冷却期内不重复推（默认规则 0 秒冷却，这里换成非交易时段过滤验证 types）
    assert asyncio.run(registry.invoke(
        "monitor", "evaluate", [_snapshot()], {"types": ["system_degraded"]})) == []


def test_remote_monitor_matches_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # inproc：采集 + 风险分 + 推送都在本进程
    (tmp_path / "inproc").mkdir()
    (tmp_path / "http").mkdir()
    local_kernel = _kernel(tmp_path / "inproc")
    local = MonitorService(
        local_kernel.advice(), tmp_path / "inproc" / "monitor_rules.json")
    local.add_rule(_rule())
    local.set_collector(_collector)
    pushed: list[dict] = []
    local.set_event_pusher(pushed.append)
    local_triggers = asyncio.run(local.tick())

    # http：规则与评估在 kkcore，采集与推送仍在本进程
    remote_kernel = _kernel(tmp_path / "http")
    registry = default_registry(remote_kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", registry.open)
    monkeypatch.setattr(
        core, "_core_rpc",
        lambda handle, method, *args, **kwargs: asyncio.run(
            registry.invoke(handle, method, list(args), dict(kwargs))),
    )
    remote = core.make_monitor_service(None, tmp_path / "http" / "unused.json")
    remote.add_rule(_rule())
    remote.set_collector(_collector)
    pushed_remote: list[dict] = []
    remote.set_event_pusher(pushed_remote.append)
    remote_triggers = asyncio.run(remote.tick())

    assert [t.message for t in local_triggers] == [t.message for t in remote_triggers]
    assert [t.level for t in remote_triggers] == ["P1"]
    assert pushed and len(pushed_remote) == len(pushed)
    for key in ("type", "level", "rule_id", "symbol", "message"):
        assert pushed_remote[0][key] == pushed[0][key]
    assert pushed_remote[0]["type"] == "alert"
    # alert_id / triggered_at 各自生成，只要都落了库就算对齐
    assert pushed_remote[0]["alert_id"].startswith("alt-")

    # 规则台账与告警都落到 kkcore 那一侧的文件/库
    assert remote.get_rule("rule-drop").target == "600519"
    assert "rule-drop" in _rules_on_disk(tmp_path / "http" / "monitor_rules.json")
    alerts = asyncio.run(remote_kernel.advice().list_alerts())
    assert [alert.id for alert in alerts] == [pushed_remote[0]["alert_id"]]


def test_remote_monitor_system_health_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非交易时段的健康检查只评估 system_degraded，跌幅规则不得触发。"""
    kernel = _kernel(tmp_path)
    registry = default_registry(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", registry.open)
    monkeypatch.setattr(
        core, "_core_rpc",
        lambda handle, method, *args, **kwargs: asyncio.run(
            registry.invoke(handle, method, list(args), dict(kwargs))),
    )
    remote = core.make_monitor_service(None, tmp_path / "unused.json")
    remote.add_rule(_rule())
    remote.add_rule(Rule(id="rule-degraded", type="system_degraded", params={},
                         cooldown_secs=0, daily_limit=10, level="P0"))

    snap = snapshot_from_dict(_snapshot())
    snap.market_online = False
    pushed: list[dict] = []
    remote.set_event_pusher(pushed.append)
    triggers = asyncio.run(remote._evaluate_and_push(snap, types=("system_degraded",)))

    assert [t.rule_id for t in triggers] == ["rule-degraded"]
    assert triggers[0].level == "P0"
    assert pushed[0]["rule_id"] == "rule-degraded"
