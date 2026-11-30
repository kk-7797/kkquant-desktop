"""未来大跌风险模型：标签改为「风险」而非「方向」，walk-forward 样本外验证。

动机
----
前序实验（时序择时 / regime 过滤 / 横截面选股，MLP 与 LightGBM）一致显示：
**收益端没有可泛化 edge**，唯一方向稳定的正向信号是「回撤改善」
（13 标的 regime 配对检验：回撤改善均值 +4.73pp，t=1.81，8/13 同向）。

这提示模型对「风险」的感知强于对「方向」的感知。因此本脚本把预测目标
从「未来 N 日涨跌」改为：

    y = 1  若未来 H 日内，从当日收盘价起的最大回撤超过 --risk-thr（默认 5%）

即一个**大跌风险预警**任务，并用共享 LightGBM（tabular 上已被证实强于 MLP）
做 walk-forward panel 训练。

评估分三层
----------
A. 判别力：样本外 AUC + 按预测风险分 5 档的实际大跌率/未来收益（检验单调性）
B. 横截面避险：每日持有池内「风险最低」的 Top-K 只，与全池等权对比
C. 单标的时序风控：预测为高风险则次日空仓，逐标的配对检验回撤/夏普改善

严格的防泄漏约束
----------------
1. 标签只用 t+1..t+H 的收益；训练样本最大 t 满足 t+H <= train_end-1。
2. 时序仓位用 **prob[t-1] 决定 pos[t]**（当日收盘后才有分数，只能作用于次日）。
3. 高风险阈值取**训练窗内**预测分布的 --risk-q 分位，不用全样本。

用法
----
    python scripts/backtest_risk.py --symbols USHA600000,USZA000001,... \
        --risk-thr 0.05 --risk-horizon 10 --topk 7 --fee 0.0003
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
logger = logging.getLogger("backtest_risk")


# --------------------------------------------------------------------------- #
# 工具                                                                         #
# --------------------------------------------------------------------------- #
def _auc(y: np.ndarray, s: np.ndarray) -> float:
    """手写 AUC（含并列平均秩），避免引入 sklearn 依赖。"""
    y = np.asarray(y, dtype=float)
    s = np.asarray(s, dtype=float)
    mask = ~np.isnan(s)
    y, s = y[mask], s[mask]
    pos = y > 0.5
    n1 = int(pos.sum())
    n0 = int(len(y) - n1)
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
    r = np.empty(len(s), dtype=float)
    r[order] = ranks
    return float((r[pos].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def _metrics(daily_ret: np.ndarray, label: str) -> dict:
    if len(daily_ret) == 0:
        return {"label": label, "total_return": 0.0, "ann_return": 0.0,
                "sharpe": 0.0, "max_drawdown": 0.0, "traded_days": 0}
    dr = np.asarray(daily_ret, dtype=float)
    eq = np.empty(len(dr))
    eq[0] = 1.0
    for t in range(1, len(dr)):
        eq[t] = eq[t - 1] * (1.0 + dr[t])
    total = eq[-1] - 1.0
    ann = (1.0 + total) ** (252.0 / len(dr)) - 1.0 if total > -1 else -1.0
    sd = float(np.std(dr))
    sharpe = float(dr.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0
    peak = np.maximum.accumulate(eq)
    mdd = float(((eq - peak) / peak).min())
    win = float((dr > 0).mean())
    return {"label": label, "total_return": round(float(total), 4),
            "ann_return": round(float(ann), 4), "sharpe": round(sharpe, 3),
            "max_drawdown": round(mdd, 4), "win_rate": round(win, 4),
            "traded_days": int(len(dr))}


def build_samples(feats: np.ndarray, closes: np.ndarray, window: int,
                  horizon: int, thr: float, upto: int):
    """构造滑窗样本；标签为未来 H 日内从当日收盘起的最大回撤是否超 thr。

    upto：可用数据的右开边界，保证 t+H <= upto-1（不越过训练窗）。
    """
    len(closes)
    hi = upto - horizon - 1          # 最大可用 t
    if hi <= window:
        return None, None
    Xs, ys = [], []
    for t in range(window, hi + 1):
        Xs.append(feats[t - window : t].reshape(-1))
        fwd = closes[t + 1 : t + horizon + 1]
        if len(fwd) == 0:
            continue
        mdd = float(fwd.min() / closes[t] - 1.0)
        ys.append(1.0 if mdd < -thr else 0.0)
    if not Xs:
        return None, None
    return np.asarray(Xs, dtype=np.float32), np.asarray(ys, dtype=np.float32)


def fwd_metrics(closes: np.ndarray, horizon: int) -> tuple[np.ndarray, np.ndarray]:
    """每日起未来 H 日的最大回撤（负）与 H 日累计收益。"""
    T = len(closes)
    mdd = np.full(T, np.nan)
    fwdret = np.full(T, np.nan)
    for t in range(T - horizon):
        seg = closes[t + 1 : t + horizon + 1]
        mdd[t] = seg.min() / closes[t] - 1.0
        fwdret[t] = closes[t + horizon] / closes[t] - 1.0
    return mdd, fwdret


# --------------------------------------------------------------------------- #
# 主流程                                                                       #
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="未来大跌风险模型 walk-forward 验证")
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--count", type=int, default=1500)
    ap.add_argument("--backend", default="http://127.0.0.1:18788")
    ap.add_argument("--train-days", type=int, default=800)
    ap.add_argument("--hold-days", type=int, default=60)
    ap.add_argument("--topk", type=int, default=7, help="横截面：持有风险最低的 K 只")
    ap.add_argument("--fee", type=float, default=0.0003)
    ap.add_argument("--risk-thr", type=float, default=0.05, help="大跌阈值，如 0.05=5%")
    ap.add_argument("--risk-horizon", type=int, default=10, help="未来观察窗口（交易日）")
    ap.add_argument("--risk-q", type=float, default=0.80, help="高风险分位阈值")
    ap.add_argument("--num-boost-round", type=int, default=200)
    ap.add_argument("--learning-rate", type=float, default=0.05)
    ap.add_argument("--min-leaf", type=int, default=50)
    ap.add_argument("--label", default="", help="报告文件名附加标签")
    args = ap.parse_args()

    try:
        import lightgbm as lgb
    except ImportError:  # pragma: no cover
        raise SystemExit("缺少 lightgbm，请先：pip install lightgbm") from None

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    H = args.risk_horizon

    # 1) 拉数据 + 特征
    store: dict[str, dict] = {}
    for sym in symbols:
        rows, src = fetch_real_klines(sym, args.count, args.backend)
        feats = _build_rows_matrix(rows)
        if feats is None or feats.shape[0] != len(rows):
            logger.warning("%s 特征构建失败，跳过", sym)
            continue
        closes = np.array([float(r["close"]) for r in rows], dtype=float)
        ret = np.zeros(len(closes))
        ret[1:] = closes[1:] / closes[:-1] - 1.0
        mdd, fwdret = fwd_metrics(closes, H)
        store[sym] = {"feats": feats, "closes": closes, "ret": ret,
                      "mdd": mdd, "fwdret": fwdret, "T": len(closes),
                      "source": src}
    if len(store) < 2:
        raise SystemExit("可用标的不足 2 只")
    T = min(d["T"] for d in store.values())
    syms = list(store.keys())
    prob = {s: np.full(T, np.nan) for s in syms}

    # 2) walk-forward：共享模型（保证跨标的可比）
    fold = 0
    train_end = args.train_days
    while train_end + args.hold_days <= T:
        test_end = min(train_end + args.hold_days, T)
        Xs, ys = [], []
        for s in syms:
            Xi, yi = build_samples(store[s]["feats"], store[s]["closes"],
                                   WINDOW, H, args.risk_thr, train_end)
            if Xi is None:
                continue
            Xs.append(Xi)
            ys.append(yi)
        if Xs:
            X = np.concatenate(Xs, axis=0)
            y = np.concatenate(ys, axis=0)
            pos_rate = float(y.mean())
            if 0.01 < pos_rate < 0.99:
                dset = lgb.Dataset(X, label=y)
                params = {
                    "objective": "binary",
                    "learning_rate": args.learning_rate,
                    "num_leaves": 31,
                    "min_data_in_leaf": args.min_leaf,
                    "feature_fraction": 0.8,
                    "bagging_fraction": 0.8,
                    "bagging_freq": 1,
                    "verbose": -1, "seed": 42, "num_threads": 4,
                }
                booster = lgb.train(params, dset, num_boost_round=args.num_boost_round)

                # 高风险阈值：取训练窗内（历史）预测分布的分位，避免用到未来
                ref_hi = max(WINDOW, train_end - 200)
                ref_idx = list(range(ref_hi, train_end - H))
                if ref_idx:
                    fb = []
                    for s in syms:
                        f = store[s]["feats"]
                        fb.append(np.stack([f[t - WINDOW:t].reshape(-1) for t in ref_idx]))
                    ref_p = booster.predict(np.concatenate(fb, axis=0).astype(np.float32))
                else:
                    ref_p = booster.predict(X)

                for s in syms:
                    f = store[s]["feats"]
                    idx = [t for t in range(train_end, test_end) if t >= WINDOW]
                    if not idx:
                        continue
                    batch = np.stack([f[t - WINDOW:t].reshape(-1)
                                      for t in idx]).astype(np.float32)
                    pp = booster.predict(batch)
                    for j, t in enumerate(idx):
                        prob[s][t] = float(pp[j])

                # 逐标的时序风控阈值（本折内各自历史分布）
                for s in syms:
                    store[s].setdefault("thr", np.full(T, np.nan))
                    q = float(np.quantile(ref_p, args.risk_q))
                    for t in range(train_end, test_end):
                        store[s]["thr"][t] = q
                fold += 1
        train_end += args.hold_days
    if fold == 0:
        raise SystemExit("walk-forward 未产生任何折")

    oos = slice(args.train_days, T)
    D = T - args.train_days

    # ---- A. 判别力：AUC + 分档单调性 ----
    all_p, all_mdd, all_fwd = [], [], []
    for s in syms:
        p = prob[s][oos]
        m = store[s]["mdd"][oos]
        f = store[s]["fwdret"][oos]
        ok = ~np.isnan(p) & ~np.isnan(m)
        all_p.append(p[ok]); all_mdd.append(m[ok]); all_fwd.append(f[ok])
    P = np.concatenate(all_p); M = np.concatenate(all_mdd); Fw = np.concatenate(all_fwd)
    y_true = (-args.risk_thr > M).astype(float)
    auc = _auc(y_true, P)

    qs = np.quantile(P, [0.2, 0.4, 0.6, 0.8])
    bins = np.digitize(P, qs)
    bucket = []
    for b in range(5):
        sel = bins == b
        if sel.sum() == 0:
            continue
        bucket.append({
            "bucket": f"Q{b+1}", "n": int(sel.sum()),
            "pred_risk_mean": round(float(P[sel].mean()), 4),
            "actual_crash_rate": round(float(y_true[sel].mean()), 4),
            "fwd_mean_mdd": round(float(M[sel].mean()), 4),
            "fwd_mean_ret": round(float(Fw[sel].mean()), 4),
        })

    # ---- B. 横截面避险：每日持有风险最低的 K 只 ----
    Pm = np.vstack([prob[s][oos] for s in syms])
    Rm = np.vstack([store[s]["ret"][oos] for s in syms])
    S = len(syms)
    K = max(1, min(args.topk, S))
    wmat = np.zeros((S, D))
    for t in range(D):
        col = Pm[:, t]
        avail = np.where(~np.isnan(col))[0]
        if len(avail) == 0:
            continue
        k = min(K, len(avail))
        safe = avail[np.argsort(col[avail])][:k]     # 风险最低
        wmat[safe, t] = 1.0 / k
    strat = np.zeros(D)
    prev = np.zeros(S)
    for t in range(D):
        turn = float(np.abs(wmat[:, t] - prev).sum())
        strat[t] = float((wmat[:, t] * Rm[:, t]).sum() - args.fee * turn)
        prev = wmat[:, t]
    bh = np.array([float(Rm[:, t].mean() - (args.fee if t == 0 else 0.0))
                   for t in range(D)])
    m_sec = _metrics(strat, f"避险 Top-{K}(风险最低,含成本)")
    m_bh = _metrics(bh, "全池等权买入持有(含成本)")

    # ---- C. 单标的时序风控：prob[t-1] 高则 t 日空仓 ----
    per_symbol = []
    for s in syms:
        p = prob[s]
        r = store[s]["ret"][oos]
        thr = store[s]["thr"][oos]
        if np.all(np.isnan(thr)):
            continue
        pos = np.ones(D)
        for t in range(D):
            if t == 0:
                continue
            pt, tt = p[oos][t - 1], thr[t - 1]
            if not np.isnan(pt) and not np.isnan(tt) and pt > tt:
                pos[t] = 0.0
        sr = np.zeros(D)
        prevp = 1.0
        for t in range(D):
            turn = abs(pos[t] - prevp)
            sr[t] = pos[t] * float(r[t]) - args.fee * turn
            prevp = pos[t]
        m_s = _metrics(sr, "风控策略")
        m_b = _metrics(np.asarray(r, dtype=float), "买入持有")
        per_symbol.append({"symbol": s, "strategy": m_s, "buyhold": m_b,
                           "exposure": round(float(pos.mean()), 4)})

    # 配对检验
    stats = {}
    if len(per_symbol) >= 3:
        ex_dd = np.array([x["strategy"]["max_drawdown"] - x["buyhold"]["max_drawdown"]
                          for x in per_symbol])
        ex_sh = np.array([x["strategy"]["sharpe"] - x["buyhold"]["sharpe"]
                          for x in per_symbol])
        ex_rt = np.array([x["strategy"]["total_return"] - x["buyhold"]["total_return"]
                          for x in per_symbol])

        def _t(a):
            n = len(a); m = float(a.mean()); sd = float(a.std(ddof=1))
            return m, (m / (sd / np.sqrt(n)) if sd > 0 else 0.0), int((a > 0).sum()), n

        stats = {}
        for nm, arr in (("回撤改善", ex_dd), ("夏普改善", ex_sh), ("超额收益", ex_rt)):
            m, t, w, n = _t(arr)
            stats[nm] = {"mean": round(m, 4), "t": round(t, 3), "win": w, "n": n}

    # ---- 输出 ----
    print("\n" + "=" * 82)
    print(f"大跌风险模型 | 池 {S} 只 | thr={args.risk_thr:.0%} | H={H} | "
          f"{fold} 折 | 维度 {N_FEATURES} | fee={args.fee}")
    print("=" * 82)
    print(f"样本外 AUC = {auc:.4f}   正样本率(未来{H}日跌超{args.risk_thr:.0%}) "
          f"= {y_true.mean():.2%}")
    print("\n[A] 预测风险分档 → 实际结果（检验单调性）")
    print(f"{'档':<6}{'样本数':>8}{'预测风险':>10}{'实际大跌率':>11}{'未来H日均回撤':>14}{'未来H日均收益':>14}")
    for b in bucket:
        print(f"{b['bucket']:<6}{b['n']:>8}{b['pred_risk_mean']:>10.3f}"
              f"{b['actual_crash_rate']:>11.2%}{b['fwd_mean_mdd']:>14.2%}"
              f"{b['fwd_mean_ret']:>14.2%}")

    print("\n[B] 横截面避险（持有风险最低的 K 只）")
    print(f"{'口径':<34}{'总收益':>10}{'年化':>10}{'夏普':>8}{'最大回撤':>10}{'交易日':>8}")
    print("-" * 82)
    for m in (m_sec, m_bh):
        print(f"{m['label']:<34}{m['total_return']*100:>9.2f}%{m['ann_return']*100:>9.2f}%"
              f"{m['sharpe']:>8.2f}{m['max_drawdown']*100:>9.2f}%{m['traded_days']:>8d}")

    print("\n[C] 单标的时序风控配对检验（预测高风险→次日空仓）")
    if stats:
        print(f"{'指标':<10}{'均值':>10}{'t 值':>9}{'胜出':>9}")
        for k, v in stats.items():
            print(f"{k:<10}{v['mean']*100:>9.2f}pp{v['t']:>9.2f}{v['win']:>6}/{v['n']}")
        print(f"\n{'标的':<12}{'策略收益':>9}{'买入持有':>10}{'超额':>9}"
              f"{'策略回撤':>10}{'BH回撤':>9}{'仓位':>7}")
        for x in per_symbol:
            s_, b_ = x["strategy"], x["buyhold"]
            print(f"{x['symbol']:<12}{s_['total_return']*100:>8.1f}%{b_['total_return']*100:>9.1f}%"
                  f"{(s_['total_return']-b_['total_return'])*100:>+8.1f}pp"
                  f"{s_['max_drawdown']*100:>9.1f}%{b_['max_drawdown']*100:>8.1f}%"
                  f"{x['exposure']:>7.0%}")
    print("\n说明：仓位用 prob[t-1] 决定（收盘后信号只能作用于次日），阈值取训练窗内分位。")
    print("      仍为流程验证，不可作投资依据。")

    out = {"model": "lightgbm_risk", "symbols": syms, "folds": fold,
           "risk_thr": args.risk_thr, "risk_horizon": H, "risk_q": args.risk_q,
           "train_days": args.train_days, "hold_days": args.hold_days,
           "fee": args.fee, "n_features": N_FEATURES,
           "auc": round(float(auc), 4), "positive_rate": round(float(y_true.mean()), 4),
           "buckets": bucket, "cross_section": {"strategy": m_sec, "buyhold": m_bh},
           "per_symbol": per_symbol, "paired_stats": stats}
    # 标的多了以后「全量拼接」会撑爆 Windows 的 260 字符路径上限（32 只实测崩在这里），
    # 因此超过阈值就折叠成「首标的 + 数量」，完整列表仍在 JSON 的 symbols 字段里。
    tag = args.symbols.replace(",", "_")
    if len(tag) > 60:
        n_ok = len(per_symbol) if per_symbol else len(syms)
        tag = f"{syms[0]}_plus{n_ok - 1}"
    suffix = "risk" + (f"_{args.label}" if args.label else "")
    report = ROOT / "scripts" / f"walkforward_{tag}_{suffix}_k{K}.json"
    report.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("报告：%s", report)


if __name__ == "__main__":
    main()
