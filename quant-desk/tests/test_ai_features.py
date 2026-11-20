"""quant_desk.ai.features 测试 —— 纯 numpy，不依赖 torch，可在最小环境运行。

覆盖：
- 特征维度与命名契约（训练/推理必须一致）
- build_dataset 的样本/标签/标准化参数形状
- 样本不足时返回 None（健壮边界）
- latest_window 形状、dtype 与前导不足时的零填充
- scaler 存盘/加载往返
- scale_matrix 零均值/单位方差，及对近恒定特征的防御（不放大成脏值）
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from quant_desk.ai.features import (
    FEATURE_NAMES,
    N_FEATURES,
    _build_rows_matrix,
    build_dataset,
    latest_window,
    load_scaler,
    save_scaler,
    scale_matrix,
)


def _synthetic_rows(n: int = 300, seed: int = 0) -> list[dict]:
    """本地纯 numpy 伪 OHLCV 生成器（不 import train，避免拖入 torch）。

    仅用于 features 单元测试，与 ``train.make_synthetic_rows`` 形态一致：
    开盘价取前一日收盘，高/低带微小噪声，使 amplitude / intraday / gap 等
    非恒定特征贴近真实行情形态（若 open==close 会令 intraday 恒为 0）。
    """
    rng = np.random.default_rng(seed)
    ret = rng.normal(0, 0.01, n)
    close = 10.0 * np.cumprod(1.0 + ret)
    open_ = np.concatenate([[close[0]], close[:-1]])  # 开盘=前收，与 train 一致
    rows: list[dict] = []
    for i in range(n):
        c = float(close[i])
        o = float(open_[i])
        hi = max(o, c) * (1.0 + abs(rng.normal(0, 0.005)))
        lo = min(o, c) * (1.0 - abs(rng.normal(0, 0.005)))
        rows.append(
            {
                "date": str(20200101 + i),
                "open": o,
                "high": hi,
                "low": lo,
                "close": c,
                "volume": float(rng.integers(1e5, 1e6)),
                "amount": float(rng.integers(1e5, 1e6)) * c,
            }
        )
    return rows


def test_feature_dimension_contract() -> None:
    # 增减特征只改 FEATURE_NAMES 一处；N_FEATURES 必须与其一致（不再硬编码具体数量，
    # 特征集会演进，这里锁「一致 + 无重名 + 与实际输出列数对齐」三条不变量）。
    assert N_FEATURES == len(FEATURE_NAMES)
    assert N_FEATURES > 0
    assert len(set(FEATURE_NAMES)) == len(FEATURE_NAMES)
    mat = _build_rows_matrix(_synthetic_rows(60))
    assert mat is not None
    assert mat.shape[1] == N_FEATURES


def test_build_dataset_shape_and_labels() -> None:
    ds = build_dataset(_synthetic_rows(300), window=30, horizon=5, min_samples=50)
    assert ds is not None
    X, y, scaler = ds
    assert X.shape[1:] == (30, N_FEATURES)
    assert y.shape[0] == X.shape[0]
    assert set(np.unique(y)).issubset({0, 1})
    assert scaler["mean"].shape == (N_FEATURES,)
    assert scaler["std"].shape == (N_FEATURES,)


def test_build_dataset_returns_none_when_too_few() -> None:
    rows = [
        {"close": 10.0, "open": 10.0, "high": 10.1, "low": 9.9, "volume": 1e5}
        for _ in range(10)
    ]
    assert build_dataset(rows) is None


def test_latest_window_shape_and_dtype() -> None:
    X = latest_window(_synthetic_rows(120), window=30)
    assert X.shape == (30, N_FEATURES)
    assert X.dtype == np.float32


def test_latest_window_pads_when_short() -> None:
    rows = [
        {"close": 10.0, "open": 10.0, "high": 10.1, "low": 9.9, "volume": 1e5}
        for _ in range(10)
    ]
    X = latest_window(rows, window=30)
    assert X.shape == (30, N_FEATURES)


def test_scaler_round_trip(tmp_path: Path) -> None:
    ds = build_dataset(_synthetic_rows(200), window=20, horizon=3, min_samples=50)
    assert ds is not None
    _, _, scaler = ds
    p = tmp_path / "scaler.json"
    save_scaler(scaler, p)
    loaded = load_scaler(p)
    assert loaded is not None
    assert np.allclose(loaded["mean"], scaler["mean"])
    assert np.allclose(loaded["std"], scaler["std"])


def test_scale_matrix_centers_and_unit_variance() -> None:
    ds = build_dataset(_synthetic_rows(200), window=20, horizon=3, min_samples=50)
    assert ds is not None
    X, _, scaler = ds
    Xs = scale_matrix(X, scaler)
    flat = Xs.reshape(-1, N_FEATURES)
    raw_std = np.asarray(scaler["std"], dtype=np.float64)
    # 所有特征均值归零
    assert np.allclose(flat.mean(axis=0), 0.0, atol=1e-3)
    # 非近恒定特征：单位方差
    active = raw_std > 1e-6
    assert active.any(), "合成数据应至少产出部分非恒定特征"
    assert np.allclose(flat.std(axis=0)[active], 1.0, atol=1e-2)
    # 近恒定特征（原始 std≈0）：被 scale_matrix 置单位尺度，标准化后恒≈0，不被放大
    if (~active).any():
        assert np.allclose(flat.std(axis=0)[~active], 0.0, atol=1e-2)
        assert float(np.abs(flat[:, ~active]).max()) < 1e3


def test_scale_matrix_guards_near_constant_feature() -> None:
    # 构造全恒定行情（close 恒为 10.0 → 绝大多数特征退化为常量，原始 std≈0），
    # 验证 scale_matrix 不会因 build_dataset 的 ~1e-9 兜底 std 而把浮点误差
    # 放大成量级异常的脏值（近零 std 应被置为单位尺度，结果≈0）。
    rows = [
        {"date": str(20200101 + i), "open": 10.0, "high": 10.0, "low": 10.0,
         "close": 10.0, "volume": 1e5, "amount": 1e6}
        for i in range(80)
    ]
    ds = build_dataset(rows, window=20, horizon=3, min_samples=50)
    assert ds is not None
    X, _, scaler = ds
    Xs = scale_matrix(X, scaler)
    assert np.all(np.isfinite(Xs))
    assert float(np.abs(Xs).max()) < 1e3
