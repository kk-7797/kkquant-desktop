"""能力矩阵仓储：落库、TTL 过期、规划中/无来源、10 秒复用。"""
from __future__ import annotations

from pathlib import Path

from quant_desk.data.probe import ProbeResult
from quant_desk.data.registry import (
    STATUS_OK,
    STATUS_UNCONFIGURED,
    STATUS_UNKNOWN,
    DataRegistry,
    runtime_modes,
)
from quant_desk.data.store import DataStore


def _registry(tmp_path: Path) -> DataRegistry:
    return DataRegistry(tmp_path / "quant_desk.sqlite3")


def _results():
    return [
        ProbeResult("PB-01", None, "fqgate", STATUS_OK, 5, detail="网关存活"),
        ProbeResult("PB-02", "quote.snapshot", "fqgate", STATUS_OK, 20),
        ProbeResult("PB-04", "bar.daily", "fqgate", STATUS_OK, 30),
        ProbeResult("PB-05", "bar.minute", "fqgate", "unsupported", 10,
                    error_class="unsupported", error_msg="HTTP 404 方法不支持"),
        ProbeResult("PB-06", "depth.l5", "fqgate", "ok", 15),
    ]


def test_local_store_coverage_turns_daily_bar_ok(tmp_path: Path) -> None:
    """本地仓有货时 bar.daily 应该是 ok，不管复权口径是不是 none。"""
    db = tmp_path / "quant_desk.sqlite3"
    store = DataStore(db)
    try:
        store.upsert_bars("600519", [
            {"date": "2026-01-05", "open": 10, "high": 11, "low": 9,
             "close": 10.5, "volume": 100, "amount": 1000},
        ], adjust="forward", source="fqgate")
        reg = DataRegistry(db, store=store)
        try:
            matrix = {item["id"]: item for item in reg.matrix()}
            daily = matrix["bar.daily"]
            assert daily["status"] == STATUS_OK
            local = [p for p in daily["providers"] if p["id"] == "local_store"][0]
            assert local["status"] == STATUS_OK
            assert "1 个标的" in local["detail"]
        finally:
            reg.close()
    finally:
        store.close()


def test_derived_capabilities_light_up_from_local_store(tmp_path: Path) -> None:
    db = tmp_path / "quant_desk.sqlite3"
    store = DataStore(db)
    try:
        before = {item["id"]: item for item in DataRegistry(db, store=store).matrix()}
        assert before["limit.pool"]["status"] == "empty"
        assert before["limit.pool"]["providers"][0]["status"] == "empty"
        store.upsert_derived("limit.pool", [
            {"symbol": "600519", "date": "2026-11-30", "limitType": "up",
             "streak": 1, "firstBoard": True, "broken": False},
        ], rule_version="cn-limit-1", source="test")
        after = {item["id"]: item for item in DataRegistry(db, store=store).matrix()}
        assert after["limit.pool"]["status"] == STATUS_OK
        local = after["limit.pool"]["providers"][0]
        assert local["id"] == "local_store"
        assert "1 个标的" in local["detail"]
        # 没有派生的画像仍必须诚实为空
        assert after["profile.security"]["status"] == "empty"
    finally:
        store.close()


def test_universe_lights_up_with_two_local_symbols(tmp_path: Path) -> None:
    db = tmp_path / "quant_desk.sqlite3"
    store = DataStore(db)
    try:
        rows = [
            {"date": "2026-01-05", "open": 10, "high": 10.2, "low": 9.8,
             "close": 10.1, "volume": 100},
            {"date": "2026-01-06", "open": 10.1, "high": 10.3, "low": 10,
             "close": 10.2, "volume": 110},
        ]
        store.upsert_bars("600000", rows, adjust="forward", source="test")
        one = {item["id"]: item for item in DataRegistry(db, store=store).matrix()}
        one_local = [p for p in one["universe.cn"]["providers"]
                     if p["id"] == "local_store"][0]
        assert one_local["status"] == "empty"
        store.upsert_bars("600519", rows, adjust="forward", source="test")
        two = {item["id"]: item for item in DataRegistry(db, store=store).matrix()}
        assert two["universe.cn"]["status"] == STATUS_OK
        local = [p for p in two["universe.cn"]["providers"]
                 if p["id"] == "local_store"][0]
        assert "2 个标的" in local["detail"]
    finally:
        store.close()


def test_save_results_builds_matrix_and_summary(tmp_path: Path) -> None:
    reg = _registry(tmp_path)
    try:
        run = reg.save_results("fqgate", _results())
        assert run["ok"] == 4
        matrix = {item["id"]: item for item in reg.matrix()}
        assert matrix["bar.daily"]["status"] == STATUS_OK
        assert matrix["bar.daily"]["providers"][0]["lastOkAt"]
        assert matrix["bar.minute"]["status"] == "unsupported"
        # 没探到的能力不能假装可用
        assert matrix["universe.cn"]["status"] == STATUS_UNKNOWN

        summary = reg.summary()
        assert summary["ok"] == 3          # quote/daily/depth
        assert summary["missing"] >= 9
        # 缺失要拆开：unsupported 只有 1 项（分钟线 404）；其余落到 empty/unknown
        assert summary["unsupported"] >= 1
        assert summary["error"] >= 0
        assert (summary["error"] + summary["unsupported"] + summary["empty"]
                + summary["unavailable"] + summary["unknown"]) == summary["missing"]
        # adj.factor 自 2026-11-30 起由本地仓真投递（导入除权除息后派生）；
        # 它按"无数据(empty)"计入缺失，不再走 planned 口径（总数仍是 12）
        # 财务/公告 2026-12-14 起由公共研究源投递，planned 从 6 降到 4；
        # 板块成分 2026-12-14 起也可由公共源按板块抓取 → planned 降到 3
        assert summary["planned"] == 3     # 后续能力
    finally:
        reg.close()


def test_planned_and_unconfigured_are_rendered_honestly(tmp_path: Path) -> None:
    reg = _registry(tmp_path)
    try:
        matrix = {item["id"]: item for item in reg.matrix()}
        # 财务：文件导入仍规划中，公共研究源默认关闭 → 整体「无来源」，
        # 不能因为有个规划来源就显示「规划中」，也不能假装可用
        assert matrix["fundamental.report"]["status"] == STATUS_UNCONFIGURED
        assert matrix["fundamental.report"]["providers"][0]["detail"]
        assert "默认关闭" in matrix["fundamental.report"]["providers"][1]["detail"]
        # L2 没有任何登记来源
        assert matrix["l2.order"]["status"] == STATUS_UNCONFIGURED
    finally:
        reg.close()


def test_public_sources_flag_turns_cell_into_unknown(tmp_path: Path) -> None:
    """开关打开后，公共源单元格回到「未探测」，探测按钮才有意义。"""
    reg = DataRegistry(tmp_path / "quant_desk.sqlite3", public_sources=True)
    try:
        matrix = {item["id"]: item for item in reg.matrix()}
        cell = [p for p in matrix["estimate.consensus"]["providers"]
                if p["id"] == "public_research"][0]
        assert cell["status"] == STATUS_UNKNOWN
    finally:
        reg.close()


def test_ttl_expiry_turns_ok_into_unknown_but_keeps_last_ok(tmp_path: Path) -> None:
    reg = _registry(tmp_path)
    try:
        reg.save_results("fqgate", _results())
        reg._conn.execute(
            "UPDATE data_capability SET last_probe_at='2020-01-01T00:00:00' "
            "WHERE capability_id='bar.daily'")
        reg._conn.commit()
        cell = [i for i in reg.matrix() if i["id"] == "bar.daily"][0]["providers"][0]
        assert cell["status"] == STATUS_UNKNOWN
        assert cell["stale"] is True
        assert cell["lastStatus"] == STATUS_OK
        assert cell["lastOkAt"]  # 保留成功时间，供「上次成功是什么时候」排查
    finally:
        reg.close()


def test_recent_run_is_reused_within_window(tmp_path: Path) -> None:
    reg = _registry(tmp_path)
    try:
        first = reg.save_results("fqgate", _results())
        cached = reg.recent_run("fqgate", within_secs=10)
        assert cached is not None
        assert cached["id"] == first["id"]
        assert cached["reused"] is True
        assert reg.recent_run("fqgate", within_secs=0) is None
    finally:
        reg.close()


def test_results_without_capability_are_kept_in_run_detail_only(tmp_path: Path) -> None:
    reg = _registry(tmp_path)
    try:
        run = reg.save_results("fqgate", _results())
        assert run["total"] == 5
        rows = reg._conn.execute("SELECT COUNT(*) FROM data_capability").fetchone()[0]
        assert rows == 4  # PB-01 没有能力 ID，只进批次明细
    finally:
        reg.close()


def test_runtime_modes_split_by_execution_mode() -> None:
    """「能取数」之外还要说清「哪个模式能用」：板块成分只在模拟/实盘投递。"""
    assert runtime_modes("bar.daily") == ["backtest", "sim", "live"]
    assert runtime_modes("sector.member") == ["sim", "live"]
    assert runtime_modes("fundamental.report") == []
    assert runtime_modes("") == []
