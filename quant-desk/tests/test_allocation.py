"""策略资金分配服务测试：等权/加权/固定额度分配、已用资金扣减与持久化重载。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.strategy.allocation import AllocationService


def test_unregistered_strategy_gets_full_capital(tmp_path: Path):
    svc = AllocationService(tmp_path / "alloc.json")
    assert svc.get_available_capital("missing") == 1_000_000.0


def test_equal_weight_splits_capital_evenly(tmp_path: Path):
    svc = AllocationService(tmp_path / "alloc.json")
    svc.set_strategy_allocation("a", "equal", weight=1.0)
    svc.set_strategy_allocation("b", "equal", weight=1.0)
    assert svc.get_available_capital("a") == 500_000.0
    assert svc.get_available_capital("b") == 500_000.0


def test_weighted_allocation_proportional(tmp_path: Path):
    svc = AllocationService(tmp_path / "alloc.json")
    svc.set_strategy_allocation("a", "equal", weight=2.0)
    svc.set_strategy_allocation("b", "equal", weight=1.0)
    # 总权重 3：a 占 2/3，b 占 1/3（份额为原始浮点，不做四舍五入）
    assert svc.get_available_capital("a") == pytest.approx(1_000_000.0 * 2 / 3)
    assert svc.get_available_capital("b") == pytest.approx(1_000_000.0 * 1 / 3)


def test_fixed_capital_subtracts_usage_and_floors_at_zero(tmp_path: Path):
    svc = AllocationService(tmp_path / "alloc.json")
    svc.set_strategy_allocation("x", "fixed", fixed_capital=80_000.0)
    svc.record_usage("x", 30_000.0)
    assert svc.get_available_capital("x") == 50_000.0
    svc.record_usage("x", 60_000.0)
    assert svc.get_available_capital("x") == 0.0


def test_usage_persists_across_service_reload(tmp_path: Path):
    path = tmp_path / "alloc.json"
    svc = AllocationService(path)
    svc.set_strategy_allocation("a", "fixed", fixed_capital=100_000.0)
    svc.record_usage("a", 40_000.0)

    reloaded = AllocationService(path)
    assert reloaded.get_available_capital("a") == 60_000.0


def test_reset_daily_usage_clears_used_capital(tmp_path: Path):
    svc = AllocationService(tmp_path / "alloc.json")
    svc.set_strategy_allocation("a", "fixed", fixed_capital=100_000.0)
    svc.record_usage("a", 40_000.0)
    svc.reset_daily_usage()
    assert svc.get_available_capital("a") == 100_000.0


def test_summary_reports_available_per_strategy(tmp_path: Path):
    svc = AllocationService(tmp_path / "alloc.json")
    svc.set_strategy_allocation("a", "fixed", fixed_capital=50_000.0)
    svc.record_usage("a", 10_000.0)
    summary = svc.summary()
    assert summary["total_capital"] == 1_000_000.0
    assert summary["strategies"]["a"]["available"] == 40_000.0
    assert summary["strategies"]["a"]["used_capital"] == 10_000.0


def test_corrupt_config_falls_back_to_defaults(tmp_path: Path):
    path = tmp_path / "alloc.json"
    path.write_text("{ not valid json", encoding="utf-8")
    svc = AllocationService(path)
    assert svc.config.total_capital == 1_000_000.0
    assert svc.get_available_capital("a") == 1_000_000.0
