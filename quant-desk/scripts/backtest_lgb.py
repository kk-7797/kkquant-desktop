"""LightGBM 版 walk-forward 横截面选股回测（与 panel MLP 严格对照）。

动机
----
``backtest_walkforward.py --mode crosspanel`` 用的是 numpy 手写的两层 MLP
（Teacher 64→32 / Student 16→8 蒸馏）。但**表格型金融特征的标准答案是 GBDT**，
浅层 MLP 在这类数据上表达力通常明显不足。

本脚本与 crosspanel **完全同设置**：同一标的池、同一 walk-forward 折划分
（train-days / hold-days）、同一成本、同一 Top-K 选股逻辑、同一"共享模型打分"
（把所有标的样本混合训练一个模型，保证分数跨标的可比）。
唯一的变量是**模型本身**，因此结果差异可直接归因于模型选择。

用法
----
    python scripts/backtest_lgb.py --symbols USHA600000,USHA600036,... \
        --topk 3 --fee 0.0003 --train-days 800 --hold-days 60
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

from train_numpy_distill import HORIZON, WINDOW, fetch_real_klines  # noqa: E402

from quant_desk.ai.features import N_FEATURES, _build_rows_matrix, build_dataset  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("backtest_lgb")


def _metrics(daily_ret: np.ndarray, label: str) -> dict:
    """由日收益序列算净值/年化/夏普/最大回撤。"""
    if len(daily_ret) == 0:
        return {"label": label, "total_return": 0.0, "ann_return": 0.0,
                "sharpe": 0.0, "max_drawdown": 0.0, "traded_days": 0}
    eq = np.empty(len(daily_ret))
    eq[0] = 1.0
    for t in range(1, len(daily_ret)):
        eq[t] = eq[t - 1] * (1.0 + daily_ret[t])
    total = eq[-1] - 1.0
    ann = (1.0 + total) ** (252.0 / len(daily_ret)) - 1.0 if total > -1 else -1.0
    sd = float(np.std(daily_ret))
    sharpe = float(daily_ret.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0
    peak = np.maximum.accumulate(eq)
    mdd = float(((eq - peak) / peak).min())
    return {"label": label, "total_return": round(float(total), 4),
            "ann_return": round(float(ann), 4), "sharpe": round(sharpe, 3),
            "max_drawdown": round(mdd, 4), "traded_days": int(len(daily_ret))}


def main() -> None:
    ap = argparse.ArgumentParser(description="LightGBM 横截面选股 walk-forward 回测")
    ap.add_argument("--symbols", required=True, help="逗号分隔，如 USHA600000,USZA000001")
    ap.add_argument("--count", type=int, default=1500)
    ap.add_argument("--backend", default="http://127.0.0.1:18788")
    ap.add_argument("--train-days", type=int, default=800)
    ap.add_argument("--hold-days", type=int, default=60)
    ap.add_argument("--topk", type=int, default=3)
    ap.add_argument("--fee", type=float, default=0.0003, help="单边换手成本")
    ap.add_argument("--num-boost-round", type=int, default=200)
    ap.add_argument("--learning-rate", type=float, default=0.05)
    ap.add_argument("--min-leaf", type=int, default=50, help="min_data_in_leaf，抗过拟合")
    ap.add_argument("--label", default="", help="报告文件名附加标签")
    args = ap.parse_args()

    try:
        import lightgbm as lgb
    except ImportError:  # pragma: no cover
        raise SystemExit("缺少 lightgbm，请先：pip install lightgbm") from None

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]

    # 1) 拉数据并构建特征
    store: dict[str, dict] = {}
    for sym in symbols:
        rows, src = fetch_real_klines(sym, args.count, args.backend)
        feats = _build_rows_matrix(rows)
        if feats is None:
            logger.warning("%s 特征构建失败，跳过", sym)
            continue
        closes = np.array([float(r["close"]) for r in rows], dtype=float)
        ret = np.zeros(len(closes))
        ret[1:] = closes[1:] / closes[:-1] - 1.0
        store[sym] = {"rows": rows, "feats": feats, "ret": ret,
                      "T": len(closes), "source": src}
    if len(store) < 2:
        raise SystemExit("可用标的不足 2 只，无法做横截面")
    T = min(d["T"] for d in store.values())
    syms = list(store.keys())
    prob = {s: np.full(T, np.nan) for s in syms}

    # 2) walk-forward：每折用所有标的的历史样本训练「一个共享模型」
    fold = 0
    train_end = args.train_days
    while train_end + args.hold_days <= T:
        test_end = min(train_end + args.hold_days, T)
        Xs: list[np.ndarray] = []
        ys: list[np.ndarray] = []
        for s in syms:
            ds = build_dataset(store[s]["rows"][:train_end],
                               window=WINDOW, horizon=HORIZON, min_samples=50)
            if ds is None:
                continue
            Xi, yi, _ = ds
            Xs.append(Xi)
            ys.append(yi)
        if Xs:
            X = np.concatenate(Xs, axis=0).astype(np.float32)   # (N, W, F)
            y = np.concatenate(ys, axis=0).astype(np.float32)
            Xf = X.reshape(len(X), -1)                          # 树模型无需标准化
            dset = lgb.Dataset(Xf, label=y)
            params = {
                "objective": "binary",
                "learning_rate": args.learning_rate,
                "num_leaves": 31,
                "min_data_in_leaf": args.min_leaf,
                "feature_fraction": 0.8,
                "bagging_fraction": 0.8,
                "bagging_freq": 1,
                "verbose": -1,
                "seed": 42,
                "num_threads": 4,
            }
            booster = lgb.train(params, dset, num_boost_round=args.num_boost_round)
            # 对 test 区间每只标的逐日打分（批量预测）
            for s in syms:
                f = store[s]["feats"]
                idx = [t for t in range(train_end, test_end) if t >= WINDOW]
                if not idx:
                    continue
                batch = np.stack([f[t - WINDOW:t].reshape(-1) for t in idx]).astype(np.float32)
                pp = booster.predict(batch)
                for j, t in enumerate(idx):
                    prob[s][t] = float(pp[j])
        fold += 1
        train_end += args.hold_days
    if fold == 0:
        raise SystemExit("walk-forward 未产生任何折")

    # 3) 横截面 Top-K 组合
    oos = slice(args.train_days, T)
    P = np.vstack([prob[s][oos] for s in syms])            # (S, D)
    R = np.vstack([store[s]["ret"][oos] for s in syms])    # (S, D)
    S, D = P.shape
    K = max(1, min(args.topk, S))
    wmat = np.zeros((S, D))
    for t in range(D):
        col = P[:, t]
        avail = np.where(~np.isnan(col))[0]
        if len(avail) == 0:
            continue
        k = min(K, len(avail))
        top = avail[np.argsort(-col[avail])][:k]
        wmat[top, t] = 1.0 / k
    strat = np.zeros(D)
    prev = np.zeros(S)
    for t in range(D):
        turn = float(np.abs(wmat[:, t] - prev).sum())
        strat[t] = float((wmat[:, t] * R[:, t]).sum() - args.fee * turn)
        prev = wmat[:, t]
    bh = np.zeros(D)
    for t in range(D):
        bh[t] = float(R[:, t].mean() - (args.fee if t == 0 else 0.0))

    m_s = _metrics(strat, f"横截面 Top-{K}(LightGBM,含成本)")
    m_b = _metrics(bh, "全池等权买入持有(含成本)")

    print("\n" + "=" * 78)
    print(f"横截面选股（LightGBM）| 池 {S} 只 | Top-{K} | fee={args.fee} "
          f"| {fold} 折 | 维度 {N_FEATURES} | rounds={args.num_boost_round}")
    print("=" * 78)
    print(f"{'口径':<30}{'总收益':>10}{'年化':>10}{'夏普':>8}{'最大回撤':>10}{'交易日':>8}")
    print("-" * 78)
    for m in (m_s, m_b):
        print(f"{m['label']:<30}{m['total_return']*100:>9.2f}%{m['ann_return']*100:>9.2f}%"
              f"{m['sharpe']:>8.2f}{m['max_drawdown']*100:>9.2f}%{m['traded_days']:>8d}")
    print("-" * 78)
    print("各标的被选中天数：")
    for i, s in enumerate(syms):
        c = int((wmat[i] > 0).sum())
        print(f"  {s:<12}{c:>5} 日  ({c / D * 100:.0f}%)")
    print("说明：与 crosspanel(MLP) 同设置对照，唯一变量是模型；树模型不做标准化。")
    print("      仍为流程验证，不可作投资依据。")

    out = {"model": "lightgbm", "symbols": syms, "topk": K, "fee": args.fee,
           "train_days": args.train_days, "hold_days": args.hold_days, "folds": fold,
           "num_boost_round": args.num_boost_round, "n_features": N_FEATURES,
           "strategy": m_s, "buyhold": m_b,
           "selected_days": {s: int((wmat[i] > 0).sum()) for i, s in enumerate(syms)}}
    tag = args.symbols.replace(",", "_")
    suffix = "lgb" + (f"_{args.label}" if args.label else "")
    report = ROOT / "scripts" / f"walkforward_{tag}_{suffix}_k{K}.json"
    report.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("报告：%s", report)


if __name__ == "__main__":
    main()
