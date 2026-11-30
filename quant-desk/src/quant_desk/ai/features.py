"""特征工程：把 FQGate 标准 OHLCV 行转成模型输入特征。

设计约束
--------
- **纯 numpy 实现**，无 pandas / torch 依赖，保证离线训练与在线推理调用的是
  同一套特征代码，避免「训练-推理特征漂移」。
- 输出固定顺序的 ``FEATURE_NAMES``，训练和推理必须保持一致。
- 指标前导窗口用 NaN 填充，``build_dataset`` 会丢弃含 NaN 的样本；
  ``latest_window`` 只取最新的 ``window`` 天，前导不足时尽量少用（不报错）。
- 提供轻量 ``StandardScaler``（训练时算 mean/std 存盘，推理时加载），
  让不同量纲的特征（RSI 0-100 vs 收益率 ~0.01）进入同一尺度。
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

# 特征列顺序——训练与推理必须完全一致，增减特征要同步改这里
# 分组：A 基础动量 / B 趋势均线 / C 量价·资金流 / D 位置·结构 / E 波动
FEATURE_NAMES = [
    # --- A 基础动量 ---
    "ret",          # 当日收益率
    "ret5",         # 5 日累计收益率
    "ret10",        # 10 日累计收益率
    "ret20",        # 20 日累计收益率
    # --- B 趋势·均线偏离 ---
    "ma5_dev",      # close / ma5 - 1
    "ma10_dev",     # close / ma10 - 1
    "ma20_dev",     # close / ma20 - 1
    "ma60_dev",     # close / ma60 - 1
    "mom12",        # close / ma12 - 1
    "rsi14",        # RSI(14)，已缩放到 0-1
    "rsi28",        # RSI(28)，已缩放到 0-1
    "macd_hist",    # MACD 柱（dif - dea），已相对缩放
    # --- C 量价·资金流代理 ---
    "vol_dev",      # volume / ma5_volume - 1
    "vol_chg1",     # 当日量 / 前日量 - 1
    "vol_ma20_dev", # volume / ma20_volume - 1
    "amount_ma5_dev",   # 成交额 / ma5(成交额) - 1（资金流代理）
    "amount_ma20_dev",  # 成交额 / ma20(成交额) - 1
    # --- D 位置·微观结构 ---
    "amplitude",    # (high - low) / close
    "intraday",     # (close - open) / (high - low + eps)，实体强弱
    "gap",          # (open - prev_close) / prev_close，跳空
    "range_pos20",  # 收盘价在 20 日高低区间的位置 0-1
    "drawdown20",   # close / max20(close) - 1（<=0）
    # --- E 波动 ---
    "boll_pct",     # (close - lower) / (upper - lower)，0-1 之间
    "volatility10", # 10 日收益率标准差
    "vol_of_vol",   # vol_ma5_dev 的 20 日标准差
]
N_FEATURES = len(FEATURE_NAMES)


# --------------------------------------------------------------------------- #
# 基础指标（向量化，纯 numpy）                                                  #
# --------------------------------------------------------------------------- #

def _sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full_like(x, np.nan, dtype=float)
    if len(x) < n:
        return out
    cs = np.cumsum(np.nan_to_num(x, nan=0.0))
    cs[n - 1:] = cs[n - 1:] - np.concatenate(([0.0], cs[:-n]))
    cnt = np.arange(1, len(x) + 1)
    cnt = np.minimum(cnt, n)
    out[n - 1:] = cs[n - 1:] / cnt[n - 1:]
    return out


def _ema(x: np.ndarray, span: int) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    out = np.full_like(x, np.nan)
    if len(x) == 0:
        return out
    alpha = 2.0 / (span + 1)
    # 种子用前 span 个的均值，避免开头一段 NaN
    seed = np.nanmean(x[:span]) if len(x) >= span else np.nanmean(x)
    prev = seed
    started = False
    for i, v in enumerate(x):
        if np.isnan(v):
            out[i] = prev if started else np.nan
            continue
        prev = v if not started else alpha * v + (1 - alpha) * prev
        started = True
        out[i] = prev
    return out


def _rsi(close: np.ndarray, period: int = 14) -> np.ndarray:
    close = np.asarray(close, dtype=float)
    out = np.full_like(close, np.nan)
    if len(close) < 2:
        return out
    delta = np.diff(close, prepend=np.nan)
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    ag = _ema(gain, period)
    al = _ema(loss, period)
    rs = np.divide(ag, al, out=np.full_like(ag, np.nan), where=al > 0)
    out = 100.0 - 100.0 / (1.0 + rs)
    out = np.clip(out, 0.0, 100.0) / 100.0  # 缩放到 0-1
    out[al == 0] = 1.0 if period else np.nan
    return out


def _macd(close: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9):
    dif = _ema(close, fast) - _ema(close, slow)
    dea = _ema(dif, signal)
    hist = dif - dea
    # 相对缩放：除以 close 的滚动标准差，避免量纲随价格漂移
    scale = np.nanstd(close) + 1e-9
    return dif / scale, dea / scale, hist / scale


def _boll(close: np.ndarray, period: int = 20, k: float = 2.0):
    mid = _sma(close, period)
    std = np.full_like(close, np.nan)
    if len(close) >= period:
        for i in range(period - 1, len(close)):
            std[i] = np.std(close[i - period + 1 : i + 1])
    upper = mid + k * std
    lower = mid - k * std
    # np.where 两个分支都会求值：近恒定窗口(denom==0)与预热期(denom==NaN)时
    # 直接除会触发 RuntimeWarning，先用安全分母占位再按条件取值。
    denom = upper - lower
    safe = np.where(denom > 0, denom, 1.0)
    width = np.where(denom > 0, (close - lower) / safe, 0.5)
    return np.clip(width, 0.0, 1.0)


def _rolling_std(x: np.ndarray, n: int) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    out = np.full_like(x, np.nan)
    for i in range(n - 1, len(x)):
        out[i] = np.std(x[i - n + 1 : i + 1])
    return out


def _rolling_min(x: np.ndarray, n: int) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    out = np.full_like(x, np.nan)
    for i in range(n - 1, len(x)):
        out[i] = np.min(x[i - n + 1 : i + 1])
    return out


def _rolling_max(x: np.ndarray, n: int) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    out = np.full_like(x, np.nan)
    for i in range(n - 1, len(x)):
        out[i] = np.max(x[i - n + 1 : i + 1])
    return out


# --------------------------------------------------------------------------- #
# 特征矩阵                                                                    #
# --------------------------------------------------------------------------- #

def _build_rows_matrix(rows: Sequence[dict[str, Any]]) -> np.ndarray | None:
    """把 OHLCV 行转成 (T, N_FEATURES) 特征矩阵。失败返回 None。"""
    if not rows:
        return None
    try:
        close = np.array([float(r["close"]) for r in rows], dtype=float)
        open_ = np.array([float(r.get("open", r["close"])) for r in rows], dtype=float)
        high = np.array([float(r.get("high", r["close"])) for r in rows], dtype=float)
        low = np.array([float(r.get("low", r["close"])) for r in rows], dtype=float)
        vol = np.array([float(r.get("volume", 0) or 0) for r in rows], dtype=float)
        # 成交额：有则用之（资金流代理），无则退化为 close*volume
        amt = np.array(
            [float(r.get("amount", float(r.get("close", 0)) * float(r.get("volume", 0) or 0)) or 0)
             for r in rows], dtype=float)
    except (KeyError, TypeError, ValueError):
        return None
    if len(close) < 30:
        return None

    # --- A 基础动量 ---
    ret = np.zeros_like(close)
    ret[1:] = np.diff(close) / close[:-1]
    ret[0] = 0.0
    ret5 = np.zeros_like(close)
    ret5[5:] = close[5:] / close[:-5] - 1.0
    ret10 = np.zeros_like(close)
    ret10[10:] = close[10:] / close[:-10] - 1.0
    ret20 = np.zeros_like(close)
    ret20[20:] = close[20:] / close[:-20] - 1.0

    # --- B 趋势·均线偏离 ---
    ma5 = _sma(close, 5)
    ma10 = _sma(close, 10)
    ma20 = _sma(close, 20)
    ma60 = _sma(close, 60)
    ma12 = _sma(close, 12)
    ma5_dev = np.divide(close, ma5, out=np.zeros_like(close), where=ma5 > 0) - 1.0
    ma10_dev = np.divide(close, ma10, out=np.zeros_like(close), where=ma10 > 0) - 1.0
    ma20_dev = np.divide(close, ma20, out=np.zeros_like(close), where=ma20 > 0) - 1.0
    ma60_dev = np.divide(close, ma60, out=np.zeros_like(close), where=ma60 > 0) - 1.0
    mom12 = np.divide(close, ma12, out=np.zeros_like(close), where=ma12 > 0) - 1.0
    rsi = _rsi(close, 14)
    rsi28 = _rsi(close, 28)
    _, _, macd_hist = _macd(close)

    # --- C 量价·资金流代理 ---
    ma5v = _sma(vol, 5)
    ma20v = _sma(vol, 20)
    ma5a = _sma(amt, 5)
    ma20a = _sma(amt, 20)
    vol_dev = np.divide(vol, ma5v, out=np.zeros_like(vol), where=ma5v > 0) - 1.0
    vol_chg1 = np.zeros_like(vol)
    vol_chg1[1:] = np.divide(vol[1:], vol[:-1], out=np.zeros_like(vol[1:]), where=vol[:-1] > 0) - 1.0
    vol_ma20_dev = np.divide(vol, ma20v, out=np.zeros_like(vol), where=ma20v > 0) - 1.0
    amount_ma5_dev = np.divide(amt, ma5a, out=np.zeros_like(amt), where=ma5a > 0) - 1.0
    amount_ma20_dev = np.divide(amt, ma20a, out=np.zeros_like(amt), where=ma20a > 0) - 1.0

    # --- D 位置·微观结构 ---
    amplitude = np.divide(high - low, close, out=np.zeros_like(close), where=close > 0)
    eps = 1e-9
    intraday = np.divide(close - open_, (high - low) + eps,
                         out=np.zeros_like(close), where=(high - low) > 0)
    prev_close = np.concatenate(([close[0]], close[:-1]))
    gap = np.divide(open_ - prev_close, prev_close, out=np.zeros_like(close), where=prev_close > 0)
    lo20 = _rolling_min(low, 20)
    hi20 = _rolling_max(high, 20)
    range_pos20 = np.divide(close - lo20, (hi20 - lo20) + eps, out=np.full_like(close, 0.5),
                            where=(hi20 - lo20) > 0)
    hi20c = _rolling_max(close, 20)
    drawdown20 = np.divide(close, hi20c, out=np.zeros_like(close), where=hi20c > 0) - 1.0

    # --- E 波动 ---
    boll_pct = _boll(close)
    volatility = _rolling_std(ret, 10)
    vol_of_vol = _rolling_std(vol_dev, 20)

    feats = np.stack(
        [
            ret, ret5, ret10, ret20,
            ma5_dev, ma10_dev, ma20_dev, ma60_dev, mom12, rsi, rsi28, macd_hist,
            vol_dev, vol_chg1, vol_ma20_dev, amount_ma5_dev, amount_ma20_dev,
            amplitude, intraday, gap, range_pos20, drawdown20,
            boll_pct, volatility, vol_of_vol,
        ],
        axis=1,
    )
    # 把仍残留的 NaN（前导指标）填 0，避免破坏张量
    feats = np.nan_to_num(feats, nan=0.0, posinf=0.0, neginf=0.0)
    return feats


def latest_window(
    rows: Sequence[dict[str, Any]], *, window: int = 30
) -> np.ndarray:
    """推理用：只取最新 ``window`` 天特征矩阵，shape (window, N_FEATURES)。"""
    feats = _build_rows_matrix(rows)
    if feats is None:
        return np.zeros((window, N_FEATURES), dtype=np.float32)
    if len(feats) >= window:
        mat = feats[-window:]
    else:
        # 不足则前补零（pad 到 window），保持 shape 稳定
        pad = np.zeros((window - len(feats), N_FEATURES), dtype=float)
        mat = np.vstack([pad, feats])
    return mat.astype(np.float32)


def build_dataset(
    rows: Sequence[dict[str, Any]],
    *,
    window: int = 30,
    horizon: int = 5,
    min_samples: int = 50,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]] | None:
    """训练用：从 OHLCV 行生成滑动窗口样本 + 标签 + 标准化参数。

    标签：未来 ``horizon`` 日累计收益 > 0 → 1（涨），否则 0（跌）。
    返回 ``(X, y, scaler)``，X shape (n, window, N_FEATURES)，y shape (n,)。
    样本不足 ``min_samples`` 返回 None。
    """
    feats = _build_rows_matrix(rows)
    if feats is None:
        return None
    closes = np.array([float(r["close"]) for r in rows], dtype=float)
    if len(closes) < window + horizon + min_samples:
        return None

    X_list: list[np.ndarray] = []
    y_list: list[int] = []
    for i in range(window, len(feats) - horizon):
        future_ret = closes[i + horizon] / closes[i] - 1.0
        y_list.append(1 if future_ret > 0 else 0)
        X_list.append(feats[i - window : i])

    if len(X_list) < min_samples:
        return None
    X = np.stack(X_list).astype(np.float32)
    y = np.array(y_list, dtype=np.int64)

    # 训练集全局标准化（按特征轴），存 mean/std 供推理复用
    mean = X.reshape(-1, N_FEATURES).mean(axis=0)
    std = X.reshape(-1, N_FEATURES).std(axis=0) + 1e-9
    scaler = {"mean": mean, "std": std}
    return X, y, scaler


# --------------------------------------------------------------------------- #
# 标准化 / scaler 存盘                                                         #
# --------------------------------------------------------------------------- #

def scale_matrix(X: np.ndarray, scaler: dict[str, np.ndarray]) -> np.ndarray:
    mean = np.asarray(scaler["mean"], dtype=np.float32)
    std = np.asarray(scaler["std"], dtype=np.float32)
    # 防御近零标准差（近似恒定特征）：避免 float32 下除以极小值把舍入误差放大成
    # 量级异常的脏值。这类特征本身无判别力，置为单位尺度后其贡献≈0，更安全。
    std_safe = np.where(std > 1e-6, std, np.float32(1.0))
    return ((X - mean) / std_safe).astype(np.float32)


def save_scaler(scaler: dict[str, np.ndarray], path: str | Path) -> None:
    path = Path(path)
    payload = {
        "mean": np.asarray(scaler["mean"]).tolist(),
        "std": np.asarray(scaler["std"]).tolist(),
        "feature_names": FEATURE_NAMES,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def load_scaler(path: str | Path) -> dict[str, np.ndarray] | None:
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {
            "mean": np.asarray(data["mean"], dtype=np.float32),
            "std": np.asarray(data["std"], dtype=np.float32),
        }
    except (ValueError, KeyError):
        return None
