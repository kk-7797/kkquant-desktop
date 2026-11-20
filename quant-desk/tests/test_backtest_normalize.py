"""backtest K 线归一化测试。

_normalize_frame 把 FQGate 返回的 K 线（字段名大小写/命名不一致）转成
backtrader 需要的 OHLCV DataFrame。归一化错误会导致回测用错价格 = 策略结论失效。
"""
from __future__ import annotations

import pytest

pd = pytest.importorskip("pandas")

from quant_desk.backtest.engine import _normalize_frame


def _sample(**overrides) -> list[dict]:
    row = {"date": "2026-01-01", "open": 8.0, "high": 8.5,
           "low": 7.8, "close": 8.3, "volume": 10000}
    row.update(overrides)
    return [row]


def test_standard_columns_preserved():
    df = _normalize_frame(pd, _sample())
    assert list(df.columns) == ["open", "high", "low", "close", "volume", "openinterest"]
    assert df.iloc[0]["close"] == 8.3


def test_date_column_alternatives():
    for col in ("day", "time", "datetime", "Date"):
        row = {"open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 100}
        row[col] = "2026-01-01"
        df = _normalize_frame(pd, [row])
        assert len(df) == 1


def test_missing_date_column_raises():
    with pytest.raises(ValueError, match="日期列"):
        _normalize_frame(pd, [{"open": 1, "close": 1}])


def test_missing_close_column_raises():
    with pytest.raises(ValueError, match="close"):
        _normalize_frame(pd, [{"date": "2026-01-01", "open": 1}])


def test_missing_ohl_filled_from_close():
    df = _normalize_frame(pd, [{"date": "2026-01-01", "close": 8.3}])
    assert df.iloc[0]["open"] == 8.3
    assert df.iloc[0]["high"] == 8.3
    assert df.iloc[0]["low"] == 8.3


def test_missing_volume_filled_zero():
    df = _normalize_frame(pd, [{"date": "2026-01-01", "close": 8.3}])
    assert df.iloc[0]["volume"] == 0.0


def test_openinterest_always_zero():
    df = _normalize_frame(pd, _sample())
    assert (df["openinterest"] == 0.0).all()


def test_uppercase_column_names_normalized():
    row = {"Date": "2026-01-01", "Open": 8.0, "High": 8.5,
           "Low": 7.8, "Close": 8.3, "Volume": 10000}
    df = _normalize_frame(pd, [row])
    assert df.iloc[0]["close"] == 8.3


def test_sorted_by_date():
    rows = [
        {"date": "2026-01-03", "close": 3},
        {"date": "2026-01-01", "close": 1},
        {"date": "2026-01-02", "close": 2},
    ]
    df = _normalize_frame(pd, rows)
    assert list(df["close"]) == [1, 2, 3]


def test_invalid_dates_dropped():
    rows = [
        {"date": "2026-01-01", "close": 1},
        {"date": "not-a-date", "close": 99},
    ]
    df = _normalize_frame(pd, rows)
    assert len(df) == 1


def test_numeric_coercion_bad_values_become_zero():
    row = {"date": "2026-01-01", "close": "oops", "volume": "bad"}
    df = _normalize_frame(pd, [row])
    assert df.iloc[0]["close"] == 0.0
    assert df.iloc[0]["volume"] == 0.0
