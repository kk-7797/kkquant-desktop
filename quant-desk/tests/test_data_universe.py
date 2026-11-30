"""横截面帧拼装：只读本地仓、自动目录与显式标的池。"""
from __future__ import annotations

from types import SimpleNamespace

from quant_desk.api.app import _cross_section_frames
from quant_desk.data.store import DataStore


def _rows(base: float) -> list[dict]:
    return [
        {"date": "2026-01-05", "open": base, "high": base + 0.2,
         "low": base - 0.2, "close": base + 0.1, "volume": 100},
        {"date": "2026-01-06", "open": base + 0.1, "high": base + 0.3,
         "low": base, "close": base + 0.2, "volume": 120},
        {"date": "2026-01-07", "open": base + 0.2, "high": base + 0.4,
         "low": base + 0.1, "close": base + 0.3, "volume": 130},
    ]


def _app(store: DataStore) -> SimpleNamespace:
    return SimpleNamespace(state=SimpleNamespace(data_store=store))


def test_cross_section_frames_auto_uses_local_universe(tmp_path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        for symbol, base in (("600000", 10), ("600519", 20), ("000001", 5)):
            store.upsert_bars(symbol, _rows(base), adjust="forward", source="test")
        frames, adjust = _cross_section_frames(
            _app(store),
            {"required": ["bar.daily", "universe.cn"], "crossSection": True,
             "universe": {"kind": "list", "symbols": []}, "adjust": "none"},
            250)
        assert adjust == "forward"
        assert len(frames) == 3
        assert {k[-6:] for k in frames} == {"600000", "600519", "000001"}
        assert all(k.startswith(("USHA", "USZA")) for k in frames)
    finally:
        store.close()


def test_cross_section_frames_respects_explicit_symbols(tmp_path) -> None:
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        for symbol, base in (("600000", 10), ("600519", 20)):
            store.upsert_bars(symbol, _rows(base), adjust="forward", source="test")
        frames, _ = _cross_section_frames(
            _app(store),
            {"required": ["bar.daily", "universe.cn"], "crossSection": True,
             "universe": {"kind": "list", "symbols": ["600519"]},
             "adjust": "forward"},
            250)
        assert len(frames) == 1
        assert next(iter(frames)).endswith("600519")
    finally:
        store.close()


def test_cross_section_frames_keeps_none_when_pool_has_data(tmp_path) -> None:
    """显式池在 none 口径已有数据时，不被其他标的的 forward 数据带偏。"""
    store = DataStore(tmp_path / "quant_desk.sqlite3")
    try:
        for symbol, base in (("600000", 10), ("600519", 20)):
            store.upsert_bars(symbol, _rows(base), adjust="none", source="test")
        for symbol, base in (("000001", 5), ("300750", 30)):
            store.upsert_bars(symbol, _rows(base), adjust="forward", source="test")
        frames, adjust = _cross_section_frames(
            _app(store),
            {"required": ["bar.daily", "universe.cn"], "crossSection": True,
             "universe": {"kind": "list", "symbols": ["600000", "600519"]},
             "adjust": "none"},
            250)
        assert adjust == "none"
        assert len(frames) == 2
    finally:
        store.close()
