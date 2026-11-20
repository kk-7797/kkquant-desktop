"""对训练好的蒸馏模型做真实历史回测（P1 基线评估）。

用法
----
    python scripts/backtest_model.py --symbol USHA600000
    python scripts/backtest_model.py --symbol USHA600000 --count 1500 --threshold 0.55

做什么
----
1. 复用 ``fetch_real_klines`` 从运行中的 quant-desk 后端拉真实日线（FQGate 网关）。
2. 用训练时保存的 scaler 对滑窗特征做标准化，逐日让蒸馏模型给出「未来上涨概率」。
3. 以概率阈值决定每日仓位（>阈值做多 / <1-阈值做空 / 之间空仓），模拟日频权益曲线。
4. 计算策略 vs 买入持有的：总收益、年化、夏普、最大回撤、胜率、持仓/交易天数。

重要
----
这只是**流程验证与基线评估**。日线涨跌弱可预测，本模型测试准确率仅 ~0.55，
回测结果不代表真实可交易 alpha，**绝不可作投资依据**。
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

from quant_desk.ai.features import N_FEATURES, _build_rows_matrix, load_scaler  # noqa: E402
from quant_desk.ai.inference import ONNXPredictor  # noqa: E402
from train_numpy_distill import WINDOW, HORIZON, fetch_real_klines  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("backtest_model")


# --------------------------------------------------------------------------- #
# 回测指标                                                                     #
# --------------------------------------------------------------------------- #
def _daily_returns(closes: np.ndarray) -> np.ndarray:
    r = np.zeros(len(closes))
    r[1:] = closes[1:] / closes[:-1] - 1.0
    return r


def _equity_curve(daily_ret: np.ndarray, pos: np.ndarray) -> np.ndarray:
    strat = pos * daily_ret
    eq = np.empty(len(strat))
    eq[0] = 1.0
    for t in range(1, len(strat)):
        eq[t] = eq[t - 1] * (1.0 + strat[t])
    return eq


def _sharpe(daily_ret: np.ndarray, ann: int = 252) -> float:
    r = daily_ret[1:] if len(daily_ret) > 1 else daily_ret
    sd = float(np.std(r))
    if sd == 0:
        return 0.0
    return float(r.mean() / sd * np.sqrt(ann))


def _max_drawdown(equity: np.ndarray) -> float:
    peak = np.maximum.accumulate(equity)
    dd = (equity - peak) / peak
    return float(dd.min())


def _metrics(closes: np.ndarray, pos: np.ndarray, label: str) -> dict[str, float]:
    daily_ret = _daily_returns(closes)
    strat_ret = pos * daily_ret
    eq = _equity_curve(daily_ret, pos)
    n = len(closes)
    total = eq[-1] - 1.0
    ann = (1.0 + total) ** (252.0 / max(n - 1, 1)) - 1.0 if total > -1 else -1.0
    long_days = int(np.sum(pos > 0.5))
    short_days = int(np.sum(pos < -0.5))
    flat_days = n - long_days - short_days
    # 胜率：做多日中当日收益为正的比例（做空则看反向）
    win = 0
    traded = 0
    for t in range(1, n):
        if pos[t] > 0.5:
            traded += 1
            win += 1 if daily_ret[t] > 0 else 0
        elif pos[t] < -0.5:
            traded += 1
            win += 1 if daily_ret[t] < 0 else 0
    win_rate = (win / traded) if traded else 0.0
    return {
        "label": label,
        "total_return": round(total, 4),
        "ann_return": round(ann, 4),
        "sharpe": round(_sharpe(strat_ret), 3),
        "max_drawdown": round(_max_drawdown(eq), 4),
        "win_rate": round(win_rate, 3),
        "long_days": long_days,
        "short_days": short_days,
        "flat_days": flat_days,
        "traded_days": traded,
    }


# --------------------------------------------------------------------------- #
# 主流程                                                                       #
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="蒸馏模型真实历史回测")
    ap.add_argument("--symbol", default="USHA600000")
    ap.add_argument("--count", type=int, default=1500)
    ap.add_argument("--backend", default="http://127.0.0.1:18788")
    ap.add_argument("--model", default=None, help="ONNX 路径（默认 ~/.quant-desk/ai_model.onnx）")
    ap.add_argument("--threshold", type=float, default=0.55)
    args = ap.parse_args()

    onnx_path = Path(args.model) if args.model else (Path.home() / ".quant-desk" / "ai_model.onnx")
    scaler = load_scaler(onnx_path.with_suffix(".scaler.json"))
    if scaler is None:
        raise RuntimeError("找不到 scaler，请先用 train_numpy_distill.py 训练导出模型")

    predictor = ONNXPredictor(onnx_path)
    logger.info("加载模型 %s（ONNX）", onnx_path)

    # 1) 拉真实日线
    rows, source = fetch_real_klines(args.symbol, args.count, args.backend)
    logger.info("真实行情 %s：%d 根日线，来源=%s", args.symbol, len(rows), source)

    # 2) 特征矩阵 + 收盘价
    feats = _build_rows_matrix(rows)
    if feats is None or len(feats) < WINDOW + 1:
        raise RuntimeError("K 线太短，无法回测")
    closes = np.array([float(r["close"]) for r in rows], dtype=float)

    # 3) 逐日生成仓位（用训练集同款 scaler 标准化）
    mean = np.asarray(scaler["mean"], dtype=np.float32)
    std = np.asarray(scaler["std"], dtype=np.float32)
    T = len(closes)
    prob_up = np.full(T, 0.5)
    for t in range(WINDOW, T):
        win = feats[t - WINDOW : t].astype(np.float32)
        x = ((win - mean) / std).astype(np.float32)[None, ...]   # (1,30,11)
        prob_up[t] = predictor.predict(x)["prob_up"]

    thr = args.threshold
    pos_long_flat = np.where(prob_up >= thr, 1.0, 0.0)          # 多/空仓
    pos_long_short = np.where(prob_up >= thr, 1.0, np.where(prob_up <= 1 - thr, -1.0, 0.0))  # 多/空/空仓

    # 4) 评估
    res_lf = _metrics(closes, pos_long_flat, "多/空仓(long/flat)")
    res_ls = _metrics(closes, pos_long_short, "多/空(long/short)")
    res_bh = _metrics(closes, np.ones(T), "买入持有(buy&hold)")

    print("\n" + "=" * 64)
    print(f"回测标的 {args.symbol}  | 真实日线 {T} 根 | 模型蒸馏 Student(ONNX) | 阈值 {thr}")
    print("=" * 64)
    hdr = f"{'策略':<22}{'总收益':>10}{'年化':>10}{'夏普':>8}{'最大回撤':>10}{'胜率':>8}{'交易天数':>10}"
    print(hdr)
    print("-" * 64)
    for r in (res_lf, res_ls, res_bh):
        print(f"{r['label']:<22}{r['total_return']*100:>9.2f}%{r['ann_return']*100:>9.2f}%"
              f"{r['sharpe']:>8.2f}{r['max_drawdown']*100:>9.2f}%{r['win_rate']*100:>7.1f}%"
              f"{r['traded_days']:>10d}")
    print("-" * 64)
    print(f"说明：多/空仓=概率≥{thr}做多、否则空仓；多/空=概率≤{1-thr:.2f}做空。")
    print(f"胜率=做多日收涨(或做空日收跌)占比。日线涨跌弱可预测，本结果仅验证流程，非投资依据。")

    out = {
        "symbol": args.symbol,
        "source": source,
        "bars": T,
        "threshold": thr,
        "results": [res_lf, res_ls, res_bh],
    }
    report_path = ROOT / "scripts" / f"backtest_{args.symbol}.json"
    report_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("回测报告已写出：%s", report_path)


if __name__ == "__main__":
    main()
