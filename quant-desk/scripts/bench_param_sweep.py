"""相位 0/1 · 参数网格性能基准与结果指纹校验。

两个用途：
1. 指纹锚点：15 组参数网格的结果 SHA256，优化前后必须逐位一致（快不等于对）。
2. A/B 基准：--mode shared 用共享行情面板，--mode independent 用逐格独立准备。

实测结论（2026-12-17，写入 scripts/baselines/PHASE1_A_REPORT.md）：
- 共享行情面板在当前 backtrader 引擎 + 365bar 规模下不产生稳定加速：profile 显示
  _normalize_frame 不在热点，cerebro.run 占 ~70%。保留该路径作为架构优化（大面板/
  多格子时有效）与正确性保证，但不宣称虚假提速。
- 真正有效的是 _price_curve 的 iterrows→向量化（~87% 提速，结果逐位一致），
  用 --mode price_curve 复现。

用法（在 quant-desk 目录）：
    .venv/Scripts/python.exe scripts/bench_param_sweep.py --repeat 3
    .venv/Scripts/python.exe scripts/bench_param_sweep.py --mode price_curve
    .venv/Scripts/python.exe scripts/bench_param_sweep.py --mode independent --out scripts/baselines/sweep_A.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_desk.backtest import run_param_sweep, sample_klines  # noqa: E402
from quant_desk.backtest.engine import _load_bt, _normalize_frame, _price_curve  # noqa: E402

GRID_15 = {"fast": [3, 5, 8], "slow": [13, 18, 21, 26, 34]}
BARS = 365


def _fingerprint(sweep: dict) -> str:
    rows = []
    for cell in sweep["cells"]:
        if cell.get("status") != "ok":
            rows.append({"params": cell["params"], "status": cell["status"]})
            continue
        rows.append({
            "params": cell["params"],
            "return_pct": round(float(cell.get("return_pct") or 0), 6),
            "max_drawdown_pct": round(float(cell.get("max_drawdown_pct") or 0), 6),
            "win_rate": round(float(cell.get("win_rate") or 0), 6),
            "final_value": round(float(cell.get("final_value") or 0), 2),
        })
    payload = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _old_price_curve(df):
    """旧 iterrows 实现，仅作 A/B 对照，不参与生产路径。"""
    rows = []
    for idx, row in df.iterrows():
        stamp = str(idx)
        if " " in stamp:
            label = stamp[:10] if stamp.split(" ", 1)[1].startswith("00:00:00") else stamp[:16]
        else:
            label = stamp[:10]
        rows.append({"date": label, "close": round(float(row["close"]), 4)})
    return rows


def bench_sweep(repeat: int, shared: bool) -> dict:
    klines = sample_klines("USHA", "600000", BARS)
    run_param_sweep(klines, strategy="sma_cross", param_grid=GRID_15)  # 预热
    timings: list[float] = []
    fp = ""
    result = None
    for _ in range(repeat):
        start = time.perf_counter()
        result = run_param_sweep(klines, strategy="sma_cross",
                                 param_grid=GRID_15, share_panel=shared)
        timings.append(time.perf_counter() - start)
        fp = _fingerprint(result)
    return {
        "path": "B_shared_panel" if shared else "A_independent_prepare",
        "repeat": repeat, "bars": BARS, "grid": GRID_15,
        "timings_sec": [round(t, 4) for t in timings],
        "median_sec": round(statistics.median(timings), 4),
        "cell_count": len(result["cells"]),
        "summary": result["summary"],
        "result_fp": fp,
    }


def bench_price_curve(repeat: int) -> dict:
    _bt, pd = _load_bt()
    df = _normalize_frame(pd, sample_klines("USHA", "600000", BARS))
    assert _price_curve(df) == _old_price_curve(df), "向量化结果必须与 iterrows 逐位一致"

    t = time.perf_counter()
    for _ in range(repeat):
        _old_price_curve(df)
    old_sec = time.perf_counter() - t
    t = time.perf_counter()
    for _ in range(repeat):
        _price_curve(df)
    new_sec = time.perf_counter() - t
    return {
        "path": "price_curve_A_vs_B",
        "repeat": repeat, "bars": BARS,
        "iterrows_sec": round(old_sec, 4),
        "vectorized_sec": round(new_sec, 4),
        "speedup_pct": round((old_sec - new_sec) / old_sec * 100, 1),
        "result_identical": True,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--mode", choices=["shared", "independent", "price_curve"],
                    default="shared")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if args.mode == "price_curve":
        data = bench_price_curve(args.repeat)
        print(f"iterrows   {args.repeat}x: {data['iterrows_sec']}s")
        print(f"vectorized {args.repeat}x: {data['vectorized_sec']}s")
        print(f"speedup    : {data['speedup_pct']}%  (result identical: {data['result_identical']})")
    else:
        data = bench_sweep(args.repeat, shared=(args.mode == "shared"))
        base_path = ROOT / "scripts" / "baselines" / "sweep_A.json"
        base_fp = json.loads(base_path.read_text(encoding="utf-8"))["result_fp"]
        print(f"path       : {data['path']}")
        print(f"grid       : {data['cell_count']} cells")
        print(f"median     : {data['median_sec']}s")
        print(f"result_fp  : {data['result_fp']}")
        print(f"matches A  : {data['result_fp'] == base_fp}")

    if args.out:
        out = ROOT / args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"written    : {out}")


if __name__ == "__main__":
    main()
