"""训练「未来大跌风险」模型并导出为生产可用格式（LightGBM 原生 + 元信息）。

动机
----
方向预测（未来涨跌）经多轮 walk-forward 验证**没有可泛化 edge**；
而把标签换成「未来 H 日内最大回撤超阈值」后，得到本项目第一个
**跨池泛化的稳健信号**：

- 两个独立 13 只标的池，样本外 AUC 均为 ~0.60
- 预测风险分 5 档 → 实际大跌率**严格单调**（池A 14.4%→31.6%，池B 12.3%→30.4%）
- 参数敏感性：thr=3%/H=5、thr=8%/H=20 下 AUC 仍 0.59~0.60（对标签参数稳健）
- 扩池到 32 只后巩固：样本外 AUC 0.6118，分档 12.4%→32.4% 仍严格单调，
  时序降仓回撤改善 +5.39pp，t=3.68，23/32 只胜出（13 只池时为 t=3.45）
- 收益端始终不显著（超额收益 -1.06pp t=-0.16、夏普 +0.31pp t=0.06）→ 只降风险

因此把这个「判别力」落地为**风险预警**能力，而非收益预测。

产出
----
- ``<out>.txt``      LightGBM 原生模型
- ``<out>.meta.json`` 训练期预测分布分位（线上把概率映射为风险等级）+ 训练信息

线上用法见 ``quant_desk/ai/inference.py`` 的 ``LGBRiskPredictor``。
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from train_numpy_distill import WINDOW, fetch_real_klines  # noqa: E402

from quant_desk.ai.features import N_FEATURES, _build_rows_matrix  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("train_risk")


def build_samples(feats: np.ndarray, closes: np.ndarray, window: int,
                  horizon: int, thr: float, upto: int | None = None):
    T = len(closes)
    hi = (T - horizon - 1) if upto is None else (upto - horizon - 1)
    if hi <= window:
        return None, None
    Xs, ys = [], []
    for t in range(window, hi + 1):
        Xs.append(feats[t - window : t].reshape(-1))
        seg = closes[t + 1 : t + horizon + 1]
        if len(seg) == 0:
            continue
        mdd = float(seg.min() / closes[t] - 1.0)
        ys.append(1.0 if mdd < -thr else 0.0)
    if not Xs:
        return None, None
    return np.asarray(Xs, dtype=np.float32), np.asarray(ys, dtype=np.float32)


def fetch_panel(symbols: list[str], count: int, backend: str,
                window: int, horizon: int, thr: float):
    """拉取多标的 K 线并构建 panel 样本（X, y, 成功标的列表）。

    供 CLI 与 P4 ``automl_pipeline.risk_retrain`` 共用，避免两处重复实现。
    """
    Xs, ys, used = [], [], []
    for sym in symbols:
        rows, src = fetch_real_klines(sym, count, backend)
        feats = _build_rows_matrix(rows)
        if feats is None or feats.shape[0] != len(rows):
            logger.warning("%s 数据不足，跳过", sym)
            continue
        closes = np.array([float(r["close"]) for r in rows], dtype=float)
        Xi, yi = build_samples(feats, closes, window, horizon, thr)
        if Xi is None:
            continue
        Xs.append(Xi); ys.append(yi); used.append(sym)
        logger.info("%s 样本 %d（正样本率 %.1f%%）", sym, len(yi), yi.mean() * 100)
    if not Xs:
        return None, None, []
    return np.concatenate(Xs, axis=0), np.concatenate(ys, axis=0), used


def auc_score(y: np.ndarray, s: np.ndarray) -> float:
    """AUC（手写，带并列秩修正；避免依赖 sklearn）。"""
    pos = y > 0.5
    n1 = int(pos.sum()); n0 = int(len(y) - n1)
    if n1 == 0 or n0 == 0:
        return float("nan")
    order = np.argsort(s, kind="mergesort")
    s_sorted = s[order]
    ranks = np.arange(1, len(s) + 1, dtype=float)
    i = 0
    while i < len(s_sorted):
        j = i
        while j + 1 < len(s_sorted) and s_sorted[j + 1] == s_sorted[i]:
            j += 1
        if j > i:
            ranks[i : j + 1] = (i + j) / 2.0 + 1.0
        i = j + 1
    r = np.empty(len(s)); r[order] = ranks
    return float((r[pos].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def train_and_export(symbols: list[str], count: int, backend: str,
                     thr: float = 0.05, horizon: int = 10,
                     num_boost_round: int = 60, learning_rate: float = 0.05,
                     min_leaf: int = 100, holdout: float = 0.2,
                     out: str | Path | None = None,
                     extra_meta: dict | None = None):
    """训练并导出风险模型，返回 ``(model_path, meta_path, meta)``。

    P4 定时重训与 CLI 共用同一条链路，保证线上模型与离线训练完全同构。
    """
    try:
        import lightgbm as lgb
    except ImportError:
        raise SystemExit("缺少 lightgbm，请先：pip install lightgbm") from None

    X, y, used = fetch_panel(symbols, count, backend, WINDOW, horizon, thr)
    if X is None:
        raise SystemExit("没有可用训练数据（FQGate 是否在线？）")

    cut = int(len(X) * (1.0 - holdout))
    Xtr, ytr, Xva, yva = X[:cut], y[:cut], X[cut:], y[cut:]

    params = {
        "objective": "binary",
        "learning_rate": learning_rate,
        "num_leaves": 31,
        "min_data_in_leaf": min_leaf,
        "feature_fraction": 0.8,
        "bagging_fraction": 0.8,
        "bagging_freq": 1,
        "verbose": -1, "seed": 42, "num_threads": 4,
    }
    booster = lgb.train(params, lgb.Dataset(Xtr, label=ytr),
                        num_boost_round=num_boost_round,
                        valid_sets=[lgb.Dataset(Xva, label=yva)],
                        callbacks=[lgb.log_evaluation(period=50)])

    pv = booster.predict(Xva)
    auc = auc_score(yva, pv)
    qs = {f"q{int(q*100)}": float(np.quantile(pv, q))
          for q in (0.2, 0.4, 0.6, 0.8, 0.9)}
    logger.info("验证集 AUC = %.4f", auc)
    logger.info("验证集预测分位 = %s", qs)

    out = Path(out) if out else Path.home() / ".quant-desk" / "ai_risk"
    out.parent.mkdir(parents=True, exist_ok=True)
    model_path = out.with_suffix(".txt")
    meta_path = Path(str(out) + ".meta.json")
    booster.save_model(str(model_path))
    meta = {
        "task": "future_crash_risk",
        "risk_thr": thr,
        "risk_horizon": horizon,
        "window": WINDOW,
        "n_features": N_FEATURES,
        "input_dim": WINDOW * N_FEATURES,
        "symbols": used,
        "n_train": int(len(Xtr)), "n_valid": int(len(Xva)),
        "val_auc": round(float(auc), 4),
        "val_positive_rate": round(float(yva.mean()), 4),
        # 验证集预测分布的一阶矩/尾部，供线上漂移监控对比
        "pred_mean": round(float(pv.mean()), 4),
        "pred_p90": round(float(np.quantile(pv, 0.9)), 4),
        "quantiles": qs,
        "num_boost_round": num_boost_round,
        "trained_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
    }
    if extra_meta:
        meta.update(extra_meta)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("模型已导出：%s", model_path)
    logger.info("元信息已导出：%s（含 pred_mean/pred_p90 供漂移监控）", meta_path)
    return model_path, meta_path, meta


def main() -> None:
    ap = argparse.ArgumentParser(description="训练未来大跌风险模型")
    # 32 只 panel（沪市主板 + 深市主板 + 创业板，跨行业）。扩池后验证 AUC 与
    # 回撤改善 t 值均优于 13 只版本（0.6118 vs 0.6036；t=3.68 vs 3.45）。
    ap.add_argument("--symbols",
                    default="USHA600000,USHA600036,USHA600519,USHA601318,"
                            "USHA600030,USHA601899,USHA600276,USHA601012,"
                            "USZA000001,USZA000858,USZA002594,USZA300750,USZA000651,"
                            "USHA600028,USHA601088,USHA600018,USHA601668,"
                            "USHA600585,USHA600104,USHA601601,USHA600690,"
                            "USZA000002,USZA000333,USZA002415,USZA300059,USZA000725,"
                            "USHA601166,USHA600887,USHA601888,USHA600309,"
                            "USZA002304,USZA300015",
                    help="多标的 panel 训练，提高泛化")
    ap.add_argument("--count", type=int, default=1500)
    ap.add_argument("--backend", default="http://127.0.0.1:18788")
    ap.add_argument("--risk-thr", type=float, default=0.05)
    ap.add_argument("--risk-horizon", type=int, default=10)
    # 60 轮 + min_leaf=100 是实测较优点：300 轮时验证 logloss 从 50 轮起回升（过拟合），
    # AUC 0.6161→0.6162 几乎无增益，故默认取小而不过拟合的那组。
    ap.add_argument("--num-boost-round", type=int, default=60)
    ap.add_argument("--learning-rate", type=float, default=0.05)
    ap.add_argument("--min-leaf", type=int, default=100)
    ap.add_argument("--holdout", type=float, default=0.2, help="末尾比例留作验证")
    ap.add_argument("--out", default=str(Path.home() / ".quant-desk" / "ai_risk"))
    args = ap.parse_args()

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    model_path, _meta_path, meta = train_and_export(
        symbols, args.count, args.backend,
        thr=args.risk_thr, horizon=args.risk_horizon,
        num_boost_round=args.num_boost_round,
        learning_rate=args.learning_rate, min_leaf=args.min_leaf,
        holdout=args.holdout, out=args.out)

    print(f"\n验证集 AUC = {meta['val_auc']:.4f}   正样本率 = {meta['val_positive_rate']:.2%}")
    print(f"模型：{model_path}")
    print(f"说明：该模型输出「未来 {args.risk_horizon} 日内回撤超 {args.risk_thr * 100:.0f}% 的概率」，"
          "用于风险预警。")
    print("      不是收益预测，不可作投资依据。")


if __name__ == "__main__":
    main()
