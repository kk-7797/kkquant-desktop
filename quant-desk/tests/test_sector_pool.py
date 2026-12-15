"""板块标的池：契约校验、模式门禁、本地成分读取。

成分来源只有**当日**快照（`sector.member` 走公共研究源，见
`clients/public_research.py`），所以它只进 `SIM_LIVE_RUNTIME_CAPABILITIES`：
拿今天的板块名单跑历史回测等于穿越（成分漂移 + 幸存者偏差），回测必须拒绝。
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from quant_desk.data.manifest import ManifestError, normalize_manifest, runtime_unsupported
from quant_desk.data.store import DataStore
from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.runner import RunManager, RunStore
from quant_desk.strategy import StrategyCreate, StrategyService, StrategyStore

SECTOR_MANIFEST = {
    "required": ["bar.daily", "sector.member"],
    "universe": {"kind": "sector", "sector": "bk0896", "limit": 10},
    "crossSection": True,
}

_POOL_CODE = """
class SectorPool:
    def __init__(self):
        self.datas = []
    def next(self):
        return None
"""


def test_sector_universe_normalises_board_code() -> None:
    m = normalize_manifest(dict(SECTOR_MANIFEST))
    assert m["universe"]["kind"] == "sector"
    assert m["universe"]["sector"] == "BK0896"      # 小写/无前缀都收敛
    assert m["universe"]["limit"] == 10
    assert m["crossSection"] is True


def test_sector_universe_needs_board_code() -> None:
    with pytest.raises(ManifestError) as err:
        normalize_manifest({"required": ["bar.daily", "sector.member"],
                            "universe": {"kind": "sector"}})
    assert "universe.sector" in str(err.value)


def test_sector_universe_needs_capability_declared() -> None:
    """用板块池却不声明 sector.member，等于隐瞒数据依赖。"""
    with pytest.raises(ManifestError) as err:
        normalize_manifest({"required": ["bar.daily"],
                            "universe": {"kind": "sector", "sector": "BK0896"}})
    assert "sector.member" in str(err.value)


def test_sector_pool_is_sim_live_only() -> None:
    m = normalize_manifest(dict(SECTOR_MANIFEST))
    assert runtime_unsupported(m, mode="sim") == []
    assert runtime_unsupported(m, mode="live") == []
    assert runtime_unsupported(m, mode="backtest") == ["sector.member"]


def test_sector_pool_symbols_come_from_local_store_only(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        assert store.sector_symbols("BK0896") == []    # 没抓过就是空，不猜、不出网
        store.upsert_research_payload(
            "sector.member", "BK0896",
            {"members": [{"symbol": "600519"}, {"symbol": "000858"},
                         {"symbol": "600519"}]},
            source="eastmoney_public", as_of="2026-12-14")
        assert store.sector_symbols("BK0896") == ["600519", "000858"]   # 去重保序
        assert store.sector_symbols("bk0896", limit=1) == ["600519"]
        assert store.sector_symbols("BK9999") == []
    finally:
        store.close()


# --- 启动：板块池展开 ---------------------------------------------------------

@pytest.fixture(autouse=True)
def _no_background_tick(monkeypatch):
    """后台循环只休眠不 tick：用例只验证启动时的标的池展开。"""
    monkeypatch.setattr("quant_desk.runner.manager.is_trading_hours",
                        lambda dt=None: False)


class _Registry:
    def get(self, code: str):
        return SimpleNamespace(
            probe=lambda **_: SimpleNamespace(
                ready=True, live_allowed=True, block_reason="", status="ready"))


async def _start(tmp_path: Path, store: DataStore | None, limit: int = 10):
    svc = StrategyService(StrategyStore(tmp_path / "strat.db"))
    strategy = await svc.create(StrategyCreate(
        name="板块池", code=_POOL_CODE, explanation="测试",
        data_requirements={
            "required": ["bar.daily", "sector.member"],
            "crossSection": False,
            "historyBars": 20,
            "universe": {"kind": "sector", "sector": "BK0896", "limit": limit},
        }))
    await svc.transition_status(strategy.id, "verified")
    manager = RunManager(
        store=RunStore(tmp_path / "runs.db"), strategy_service=svc,
        market=SimpleNamespace(), paper_account=PaperTradingAccount(),
        fqgate_trade=SimpleNamespace(), trader=SimpleNamespace(),
        registry=_Registry(), data_store=store)
    try:
        run = await manager.start_run(strategy_id=strategy.id, mode="sim",
                                      symbols=[], capital=100_000.0)
        return manager, run
    except Exception:
        manager.shutdown()
        raise


async def test_start_expands_sector_pool_from_local_store(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        store.upsert_research_payload(
            "sector.member", "BK0896",
            {"members": [{"symbol": "600519"}, {"symbol": "000858"}]},
            source="eastmoney_public", as_of="2026-12-14")
        manager, run = await _start(tmp_path, store)
        try:
            assert run.symbols_source == "sector"
            assert {s[-6:] for s in run.symbols} == {"600519", "000858"}
            events = manager.store.list_events(run.id)
            assert any('"event": "sector_universe"' in str(e["detail"])
                       for e in events)
        finally:
            manager.shutdown()
    finally:
        store.close()


async def test_start_without_cached_sector_fails_closed(tmp_path: Path) -> None:
    """没抓过成分就不许启动：启动时不出网，也不拿空池子当"跑起来了"。"""
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        with pytest.raises(ValueError, match="成分数据"):
            await _start(tmp_path, store)
    finally:
        store.close()
