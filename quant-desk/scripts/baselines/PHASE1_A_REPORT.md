# Phase 1-A：行情面板与回测计算优化报告

日期：2026-12-17

## 做了什么

1. **共享行情面板路径**（`engine.py`）：`run_param_sweep` 默认预规范化一次行情，15 格复用同一份 DataFrame；新增 `share_panel` 开关可回退逐格路径做 A/B。`run_backtest` / `_run_backtest_with_factory` 加内部 `_prepared_df` 入口，单次调用行为不变。
2. **`_price_curve` 向量化**：`iterrows` 逐行构造 Series 改为遍历 index + `close.to_numpy()`。

## 结果指纹：两条路径逐位一致

```
A(逐格) fp = 7704ebd5f087398f6e35f5352a9d04bdcb58aae0a2abcf11f52f2274dbd76732
B(共享) fp = 7704ebd5f087398f6e35f5352a9d04bdcb58aae0a2abcf11f52f2274dbd76732
matches   = True
```

交易结论零改变。这是最重要的验收项——快不等于对。

## 性能：诚实结论

### 共享行情面板 —— 当前规模下无稳定加速

同进程交替多轮 A/B（15 格 × 365 bar）：

| 路径 | 中位数 |
|---|---|
| A 逐格独立准备 | ~1.09s |
| B 共享面板 | ~1.34s |

B 反而略慢。原因：profile 显示一次 sweep 10s 里 `cerebro.run()` 占 7.2s（事件驱动逐 bar 跑 15 遍），`_normalize_frame` 根本不在热点。共享一份小 DataFrame 省不下多少，还引入跨 cerebro 复用开销。

**这印证了最初分析里的判断：不能盲目移植 TSP 的"共享面板 -68%"。** TSP 的收益来自它的 Polars 矩阵编码路径，backtrader 的瓶颈在别处。

共享面板仍保留（默认开启）的理由：
- 结果正确、不破坏任何行为；
- 面板变大（分钟级/多年历史）或格子数变多时，`_normalize_frame` 成本会上升，这条路届时有效；
- 为 Phase 2 因子计算的多组复用预留架构。

### `_price_curve` 向量化 —— 真实有效

```
iterrows   20x: 0.3941s
vectorized 20x: 0.0644s
speedup    : 83.7%（结果 identical: True）
```

profile 里 `_price_curve` 原占 1.7s（15 格 × 365 行 iterrows）。这是本次真正落地的提速。

## 下一步（若要继续提速）

真正的瓶颈是 `cerebro.run()` 逐 bar 事件驱动。方向：
- 参数扫描场景用向量化 backtest 内核（Polars/NumPy）替代 backtrader，但必须保留 backtrader 作为实盘同语义引擎，且做双引擎结果对拍；
- 或并行跑网格各格（进程池），绕开单线程事件循环。

两者都比"共享面板"改动大，应在有明确基准收益预期后再做。

## 复现命令

```
.venv/Scripts/python.exe scripts/bench_param_sweep.py --mode shared --repeat 3
.venv/Scripts/python.exe scripts/bench_param_sweep.py --mode price_curve --repeat 20
.venv/Scripts/python.exe -m pytest -m kernel_guard -q
```
