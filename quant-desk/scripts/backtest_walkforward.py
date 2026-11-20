"""Walk-forward（滚动窗口）样本外回测 —— 严谨版 P1 评估（多标的 / 多策略 / 含成本）。

相较 ``backtest_model.py``（样本内）与初版 walk-forward（仅多/空硬开关、无成本、单标的），本版：

- **多策略**：``--mode``
    - ``longshort``：概率≥阈值多、≤1-阈值空、否则空仓（初版行为）
    - ``scaled``：仓位 = 2·prob_up − 1 连续缩放（按置信度调仓，非硬开关）
    - ``filter``：仅在「模型看多 且 处于弱势(20日回调或低位)」时做多，否则空仓
- **交易成本**：``--fee`` 按换手额计（双边），避免高估表现
- **多标的**：``--symbols`` 逗号分隔，等权聚合为组合，与等权买入持有（含成本）对比
- 仍是**样本外**：每折只用历史训练，仅预测未来；训练窗期空仓。

注意：仍为流程验证，模型极小、单/少因子、未含停牌与流动性约束，不可作投资依据。
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from quant_desk.ai.features import N_FEATURES, _build_rows_matrix, build_dataset  # noqa: E402
from quant_desk.ai.inference import ONNXPredictor  # noqa: E402
from train_numpy_distill import (  # noqa: E402
    HORIZON,
    WINDOW,
    build_training_set,
    export_onnx,
    fetch_real_klines,
    train_student,
    train_teacher,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("backtest_walkforward")


# --------------------------------------------------------------------------- #
# 样本外指标（基于一段收益序列 + 仓位序列 + 成本）                              #
# --------------------------------------------------------------------------- #
def _metrics_from_returns(ret: np.ndarray, pos: np.ndarray, label: str,
                          fee: float = 0.0) -> dict:
    if len(ret) == 0:
        return {"label": label, "total_return": 0, "ann_return": 0, "sharpe": 0,
                "max_drawdown": 0, "win_rate": 0, "traded_days": 0}
    strat = np.zeros(len(ret))
    prev = 0.0
    for t in range(len(ret)):
        turn = abs(float(pos[t]) - prev)
        strat[t] = float(pos[t]) * ret[t] - fee * turn
        prev = float(pos[t])
    eq = np.empty(len(strat))
    eq[0] = 1.0
    for t in range(1, len(strat)):
        eq[t] = eq[t - 1] * (1.0 + strat[t])
    total = eq[-1] - 1.0
    ann = (1.0 + total) ** (252.0 / len(ret)) - 1.0 if total > -1 else -1.0
    sd = float(np.std(strat))
    sharpe = float(strat.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0
    peak = np.maximum.accumulate(eq)
    maxdd = float(((eq - peak) / peak).min())
    traded = int(np.sum(np.abs(pos) > 1e-6))
    win = sum(1 for t in range(len(strat))
              if (pos[t] > 1e-6 and ret[t] > 0) or (pos[t] < -1e-6 and ret[t] < 0))
    win_rate = win / traded if traded else 0.0
    return {
        "label": label, "total_return": round(total, 4), "ann_return": round(ann, 4),
        "sharpe": round(sharpe, 3), "max_drawdown": round(maxdd, 4),
        "win_rate": round(win_rate, 3), "traded_days": traded,
    }


def _position_for(p: float, mode: str, thr: float,
                   weak: bool = False, long_only: bool = True) -> float:
    """把 prob_up 映射成仓位。weak = 当前处于弱势区（20 日回调/区间低位）。

    - scaled    ：仓位 = 2·p − 1，连续缩放（可能做空）
    - regime    ：强势区不干预（满仓，避免踏空）；弱势区才启用模型信号，
                  且只允许「减仓到 0」，不做空 —— 即把模型当风险开关
    - filter/longshort：离散择时，p≥thr 做多、p≤1−thr 做空（long_only 时转空仓）
    """
    if mode == "scaled":
        return float(np.clip(2.0 * p - 1.0, -1.0, 1.0))
    if mode == "regime":
        if not weak:
            return 1.0
        return float(np.clip(2.0 * p - 1.0, 0.0, 1.0))
    # longshort / filter：离散多/空/空仓
    if p >= thr:
        return 1.0
    if p <= 1.0 - thr:
        return -1.0 if not long_only else 0.0
    return 0.0


def _train_fold(rows_train: list[dict], epochs: int, h1: int, h2: int):
    """在训练窗上训练蒸馏模型，导出临时 ONNX，返回 (predictor, mean, std)。"""
    Xf, y, scaler = build_training_set(rows_train)
    mean = np.asarray(scaler["mean"], np.float32)
    std = np.asarray(scaler["std"], np.float32)
    n = len(Xf)
    cut = int(n * 0.8)
    teacher = train_teacher(Xf[:cut], y[:cut], h1=h1, h2=h2, epochs=epochs, lr=0.01)
    t_logits = teacher.forward(Xf)
    student = train_student(Xf[:cut], y[:cut], t_logits[:cut], h1=h1, h2=h2,
                            alpha=0.7, T=4.0, epochs=epochs, lr=0.01)
    tmp = Path(tempfile.gettempdir()) / f"wf_student_{id(rows_train)}.onnx"
    export_onnx(student, h1=h1, h2=h2, path=tmp)
    return ONNXPredictor(tmp), mean, std


def _walkforward_one(symbol: str, count: int, backend: str, *,
                     mode: str, fee: float, thr: float,
                     train_days: int, hold_days: int, epochs: int,
                     h1: int, h2: int) -> dict | None:
    """对单个标的跑 walk-forward，返回该标的样本外 日收益/仓位 序列与来源等。"""
    rows, source = fetch_real_klines(symbol, count, backend)
    feats = _build_rows_matrix(rows)
    closes = np.array([float(r["close"]) for r in rows], dtype=float)
    T = len(closes)
    if T < train_days + hold_days + WINDOW + HORIZON:
        logger.warning("%s 数据不足（%d 根），跳过", symbol, T)
        return None
    daily_ret = np.zeros(T)
    daily_ret[1:] = closes[1:] / closes[:-1] - 1.0

    # 弱势判定序列（20 日回调 / 处于 20 日区间低位）——供 filter、regime 模式使用。
    # 注意：必须用「过去 20 日」滚动窗口，不能对全序列做 accumulate（会变成全局极值、
    # 且对 lo20 会引入未来数据 = 前视泄漏）。
    N = 20
    hi20 = np.empty(T)
    lo20 = np.empty(T)
    for i in range(T):
        s = max(0, i - N + 1)
        hi20[i] = closes[s : i + 1].max()
        lo20[i] = closes[s : i + 1].min()
    dd20 = closes / hi20 - 1.0
    range_pos = (closes - lo20) / (hi20 - lo20 + 1e-9)
    weak = (dd20 < -0.05) | (range_pos < 0.4)

    pos = np.zeros(T)
    prob = np.full(T, np.nan)      # 每日模型原始上涨概率（横截面排序用）
    covered = np.zeros(T, dtype=bool)   # 被某个 fold 预测覆盖的样本外交易日
    fold = 0
    train_end = train_days
    while train_end + hold_days <= T:
        test_end = min(train_end + hold_days, T)
        predictor, mean, std = _train_fold(rows[:train_end], epochs, h1, h2)
        for t in range(train_end, test_end):
            covered[t] = True
            if t >= WINDOW:
                win = feats[t - WINDOW:t].astype(np.float32)
                x = ((win - mean) / std).astype(np.float32)[None, ...]
                p = predictor.predict(x)["prob_up"]
                # 关键（防泄漏）：weak[t] 依赖当日收盘价 closes[t]，只能用于决定「明日」
                # 仓位。若拿它决定当日 pos[t]，等于当日收盘后才知道弱势再去赚当日收益。
                w = bool(weak[t - 1]) if (mode in ("filter", "regime") and t >= 1) else False
                # crosssec 下组合层要用原始概率做截面排序，单标的 pos 仅作参考(按 scaled)
                eff_mode = "scaled" if mode == "crosssec" else mode
                prob[t] = p
                pos[t] = _position_for(p, eff_mode, thr, weak=w,
                                       long_only=(eff_mode != "longshort"))
        fold += 1
        train_end += hold_days

    if fold == 0:
        return None
    # 关键：对比必须落在「全部被预测覆盖的样本外交易日」上，而不是只取有持仓的日子。
    # 否则策略空仓避跌的日子会被同时从买入持有的对比中剔除，导致对比虚高、不公平。
    oos_idx = np.where(covered)[0]
    if len(oos_idx) < 30:
        logger.warning("%s 样本外交易日过少(%d)，跳过", symbol, len(oos_idx))
        return None
    return {
        "symbol": symbol, "source": source, "bars": T, "folds": fold,
        "oos_ret": daily_ret[oos_idx], "oos_pos": pos[oos_idx],
        "oos_prob": prob[oos_idx], "oos_weak": weak[oos_idx],
        "oos_traded": int(np.sum(np.abs(pos[oos_idx]) > 1e-6)),
    }


def _walkforward_panel(symbols: list[str], count: int, backend: str, *,
                       topk: int, fee: float, train_days: int, hold_days: int,
                       epochs: int, h1: int, h2: int) -> dict:
    """横截面选股（panel 版）：所有标的共用「同一个模型」训练与打分。

    为什么需要它：``crosssec`` 模式是每只标的各训一个模型，各模型的概率校准互不
    相同（A 的模型习惯性输出 0.6、B 的 0.4），**跨模型分数不可比**，直接排序没有
    意义。这里把所有标的的样本混合后训练一个共享模型，并用统一 scaler，分数才在
    同一尺度上可比 —— 这才是横截面选股的正确做法。
    """
    store: dict[str, dict] = {}
    for sym in symbols:
        rows, src = fetch_real_klines(sym, count, backend)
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
        raise RuntimeError("可用标的不足 2 只，无法做横截面")
    T = min(d["T"] for d in store.values())
    syms = list(store.keys())
    prob = {s: np.full(T, np.nan) for s in syms}

    fold = 0
    train_end = train_days
    while train_end + hold_days <= T:
        test_end = min(train_end + hold_days, T)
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
            y = np.concatenate(ys, axis=0)
            N = len(X)
            Xf = X.reshape(N, -1)
            mean = Xf.mean(axis=0)
            std = Xf.std(axis=0)
            std[std < 1e-6] = 1.0
            Xn = ((Xf - mean) / std).astype(np.float32)
            cut = int(N * 0.8)
            teacher = train_teacher(Xn[:cut], y[:cut], h1=h1, h2=h2,
                                    epochs=epochs, lr=0.01)
            t_logits = teacher.forward(Xn)
            student = train_student(Xn[:cut], y[:cut], t_logits[:cut], h1=h1, h2=h2,
                                    alpha=0.7, T=4.0, epochs=epochs, lr=0.01)
            tmp = Path(tempfile.gettempdir()) / f"wf_panel_{fold}.onnx"
            export_onnx(student, h1=h1, h2=h2, path=tmp)
            predictor = ONNXPredictor(tmp)
            for s in syms:
                f = store[s]["feats"]
                for t in range(train_end, test_end):
                    if t >= WINDOW:
                        win = f[t - WINDOW:t].astype(np.float32)
                        x = ((win.reshape(-1) - mean) / std).astype(np.float32)
                        prob[s][t] = predictor.predict(
                            x.reshape(1, WINDOW, N_FEATURES))["prob_up"]
        fold += 1
        train_end += hold_days
    if fold == 0:
        raise RuntimeError("panel walk-forward 未产生任何折")

    oos = slice(train_days, T)
    P = np.vstack([prob[s][oos] for s in syms])            # (S, D)
    R = np.vstack([store[s]["ret"][oos] for s in syms])    # (S, D)
    S, D = P.shape
    K = max(1, min(topk, S))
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
        strat[t] = float((wmat[:, t] * R[:, t]).sum() - fee * turn)
        prev = wmat[:, t]
    bh = np.zeros(D)
    for t in range(D):
        bh[t] = float(R[:, t].mean() - (fee if t == 0 else 0.0))
    return {"syms": syms, "folds": fold, "days": D, "K": K,
            "strat": strat, "bh": bh,
            "sel_counts": {s: int((wmat[i] > 0).sum())
                           for i, s in enumerate(syms)},
            "sources": {s: store[s]["source"] for s in syms}}


def main() -> None:
    ap = argparse.ArgumentParser(description="Walk-forward 样本外回测（多标的/多策略/含成本）")
    ap.add_argument("--symbols", default="USHA600000",
                    help="逗号分隔的标的，如 USHA600000,USHA000001,USHA300750")
    ap.add_argument("--count", type=int, default=1500)
    ap.add_argument("--backend", default="http://127.0.0.1:18788")
    ap.add_argument("--train-days", type=int, default=800)
    ap.add_argument("--hold-days", type=int, default=30)
    ap.add_argument("--epochs", type=int, default=300)
    ap.add_argument("--h1", type=int, default=24, help="Student 隐藏层1（比初版更宽，承接更多因子）")
    ap.add_argument("--h2", type=int, default=12)
    ap.add_argument("--mode", choices=["longshort", "scaled", "filter", "regime",
                                      "crosssec", "crosspanel"],
                    default="regime",
                    help="regime=仅弱势区启用模型减仓；crosspanel=横截面Top-K选股(共享模型,推荐)；"
                         "crosssec=横截面(各标的独立模型,分数不可比,仅对照)；"
                         "scaled=连续缩放；filter/longshort=离散择时")
    ap.add_argument("--topk", type=int, default=3,
                    help="crosssec 模式：每日按预测概率排序后持有的标的数")
    ap.add_argument("--threshold", type=float, default=0.55)
    ap.add_argument("--fee", type=float, default=0.0003, help="单边换手成本（含印花税+佣金）")
    ap.add_argument("--label", default="",
                    help="报告文件名附加标签，用于参数扫描时区分配置（如 t800_h30）")
    args = ap.parse_args()

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]

    if args.mode == "crosspanel":
        res = _walkforward_panel(symbols, args.count, args.backend, topk=args.topk,
                                 fee=args.fee, train_days=args.train_days,
                                 hold_days=args.hold_days, epochs=args.epochs,
                                 h1=args.h1, h2=args.h2)
        m_s = _metrics_from_returns_combined(res["strat"],
                                             label=f"横截面 Top-{res['K']}(含成本)")
        m_b = _metrics_from_returns_combined(res["bh"], label="全池等权买入持有(含成本)")
        print("\n" + "=" * 78)
        print(f"横截面选股（panel 共享模型）| 池 {len(res['syms'])} 只 | Top-{res['K']} "
              f"| fee={args.fee} | {res['folds']} 折 | 维度 {N_FEATURES}")
        print("=" * 78)
        print(f"{'口径':<26}{'总收益':>10}{'年化':>10}{'夏普':>8}{'最大回撤':>10}{'交易日':>8}")
        print("-" * 78)
        for m in (m_s, m_b):
            print(f"{m['label']:<26}{m['total_return']*100:>9.2f}%{m['ann_return']*100:>9.2f}%"
                  f"{m['sharpe']:>8.2f}{m['max_drawdown']*100:>9.2f}%{m['traded_days']:>8d}")
        print("-" * 78)
        print("各标的被选中天数（检查是否过度集中）：")
        for s, c in res["sel_counts"].items():
            print(f"  {s:<12}{c:>5} 日  ({c / res['days'] * 100:.0f}%)")
        print("说明：所有标的共用同一模型+统一 scaler，分数可比；仍为流程验证，不可作投资依据。")
        out = {"mode": "crosspanel", "symbols": res["syms"], "topk": res["K"],
               "fee": args.fee, "train_days": args.train_days,
               "hold_days": args.hold_days, "folds": res["folds"],
               "n_features": N_FEATURES, "strategy": m_s, "buyhold": m_b,
               "selected_days": res["sel_counts"]}
        tag = args.symbols.replace(",", "_")
        report = ROOT / "scripts" / f"walkforward_{tag}_crosspanel_k{args.topk}.json"
        report.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("横截面回测报告：%s", report)
        return

    results = []
    for sym in symbols:
        logger.info("开始 walk-forward：%s（mode=%s, fee=%.4f）", sym, args.mode, args.fee)
        r = _walkforward_one(
            sym, args.count, args.backend, mode=args.mode, fee=args.fee,
            thr=args.threshold, train_days=args.train_days, hold_days=args.hold_days,
            epochs=args.epochs, h1=args.h1, h2=args.h2,
        )
        if r:
            results.append(r)

    if not results:
        raise RuntimeError("所有标的均未产生有效样本外结果")

    # 各标的样本外序列截断到最短长度后对齐
    minlen = min(len(r["oos_ret"]) for r in results)
    strat_combined = np.zeros(minlen)
    bh_combined = np.zeros(minlen)

    if args.mode == "crosssec":
        # ---- 横截面 top-K 选股：每日按模型概率排序，等权持有概率最高的 K 只 ----
        P = np.vstack([r["oos_prob"][:minlen] for r in results])   # (S, D)
        R = np.vstack([r["oos_ret"][:minlen] for r in results])    # (S, D)
        S, D = P.shape
        K = max(1, min(args.topk, S))
        wmat = np.zeros((S, D))
        for t in range(D):
            col = P[:, t]
            if np.isnan(col).any():     # 该日有标的无预测 → 只在有预测的里选
                avail = np.where(~np.isnan(col))[0]
            else:
                avail = np.arange(S)
            if len(avail) == 0:
                continue
            k = min(K, len(avail))
            top = avail[np.argsort(-col[avail])][:k]
            wmat[top, t] = 1.0 / k
        prev = np.zeros(S)
        for t in range(D):
            turn = float(np.abs(wmat[:, t] - prev).sum())
            strat_combined[t] = float((wmat[:, t] * R[:, t]).sum() - args.fee * turn)
            prev = wmat[:, t]
        # 基准：全池等权买入持有（组合层面，含一次建仓成本）
        for t in range(D):
            bh_combined[t] = float(R[:, t].mean() - (args.fee if t == 0 else 0.0))
        logger.info("横截面选股：池 %d 只，每日持 Top-%d，样本外 %d 日", S, K, D)
    else:
        # ---- 原逻辑：各标的分别按 pos 独立择时，再等权平均 ----
        for r in results:
            ret = r["oos_ret"][:minlen]
            pos = r["oos_pos"][:minlen]
            prev = 0.0
            for t in range(minlen):
                turn = abs(float(pos[t]) - prev)
                strat_combined[t] += float(pos[t]) * ret[t] - args.fee * turn
                prev = float(pos[t])
            for t in range(minlen):
                cost = args.fee if t == 0 else 0.0
                bh_combined[t] += ret[t] - cost
        strat_combined /= len(results)
        bh_combined /= len(results)

    res_strat = _metrics_from_returns_combined(strat_combined, label="组合 策略(含成本)")
    res_bh = _metrics_from_returns_combined(bh_combined, label="组合 买入持有(含成本)")

    # 逐标的明细
    per_symbol = []
    for r in results:
        m_s = _metrics_from_returns(r["oos_ret"], r["oos_pos"],
                                    f"{r['symbol']} 策略", fee=args.fee)
        m_b = _metrics_from_returns(r["oos_ret"], np.ones_like(r["oos_ret"]),
                                    f"{r['symbol']} 买入持有", fee=args.fee)
        per_symbol.append((m_s, m_b))

    print("\n" + "=" * 78)
    print(f"Walk-forward 样本外 | 标的={args.symbols} | mode={args.mode} | fee={args.fee}")
    print(f"训练窗 {args.train_days} / 预测 {args.hold_days} / 阈值 {args.threshold} "
          f"/ 维度 {N_FEATURES} / 组合等权 {len(results)} 标的")
    print("=" * 78)
    hdr = f"{'口径':<22}{'总收益':>10}{'年化':>10}{'夏普':>8}{'最大回撤':>10}{'胜率':>8}{'交易日':>8}"
    print(hdr)
    print("-" * 78)
    for m_s, m_b in per_symbol:
        for m in (m_s, m_b):
            print(f"{m['label']:<22}{m['total_return']*100:>9.2f}%{m['ann_return']*100:>9.2f}%"
                  f"{m['sharpe']:>8.2f}{m['max_drawdown']*100:>9.2f}%{m['win_rate']*100:>7.1f}%"
                  f"{m['traded_days']:>8d}")
        print("-" * 78)
    print(f"{res_strat['label']:<22}{res_strat['total_return']*100:>9.2f}%{res_strat['ann_return']*100:>9.2f}%"
          f"{res_strat['sharpe']:>8.2f}{res_strat['max_drawdown']*100:>9.2f}%{res_strat['win_rate']*100:>7.1f}%"
          f"{res_strat['traded_days']:>8d}")
    print(f"{res_bh['label']:<22}{res_bh['total_return']*100:>9.2f}%{res_bh['ann_return']*100:>9.2f}%"
          f"{res_bh['sharpe']:>8.2f}{res_bh['max_drawdown']*100:>9.2f}%{res_bh['win_rate']*100:>7.1f}%"
          f"{res_bh['traded_days']:>8d}")
    print("-" * 78)
    print("说明：仅样本外(OOS)计入；策略含 --fee 双边换手成本；买入持有含一次建仓成本。")
    print("组合=各标的样本外日收益等权平均。模型极小、因子少，仅流程验证，不可作投资依据。")

    out = {
        "symbols": symbols, "mode": args.mode, "fee": args.fee,
        "train_days": args.train_days, "hold_days": args.hold_days,
        "threshold": args.threshold, "n_features": N_FEATURES,
        "topk": args.topk,
        "per_symbol": [{"symbol": r["symbol"], "source": r["source"],
                        "oos_days": int(len(r["oos_ret"])),
                        "weak_ratio": round(float(r["oos_weak"].mean()), 3),
                        "strategy": m_s, "buyhold": m_b}
                       for r, (m_s, m_b) in zip(results, per_symbol)],
        "combined": {"strategy": res_strat, "buyhold": res_bh},
    }
    tag = args.symbols.replace(",", "_")
    suffix = args.mode + (f"_{args.label}" if args.label else "")
    report = ROOT / "scripts" / f"walkforward_{tag}_{suffix}.json"
    report.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("样本外回测报告：%s", report)


def _metrics_from_returns_combined(daily_strat_ret: np.ndarray, label: str = "组合") -> dict:
    """组合已含成本后的净值序列指标（仓位恒为 1，仅算净值/夏普/回撤）。"""
    eq = np.empty(len(daily_strat_ret))
    eq[0] = 1.0
    for t in range(1, len(daily_strat_ret)):
        eq[t] = eq[t - 1] * (1.0 + daily_strat_ret[t])
    total = eq[-1] - 1.0
    ann = (1.0 + total) ** (252.0 / len(daily_strat_ret)) - 1.0 if total > -1 else -1.0
    sd = float(np.std(daily_strat_ret))
    sharpe = float(daily_strat_ret.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0
    peak = np.maximum.accumulate(eq)
    maxdd = float(((eq - peak) / peak).min())
    return {
        "label": label, "total_return": round(total, 4),
        "ann_return": round(ann, 4), "sharpe": round(sharpe, 3),
        "max_drawdown": round(maxdd, 4), "win_rate": 0.0, "traded_days": len(daily_strat_ret),
    }


if __name__ == "__main__":
    main()
