# Phase 2-A · 因子工具链落地报告

## 做了什么

新增独立 `factor/` 纯函数模块（无 I/O、不撮合、不落库），三件套：

1. **内置因子**（`definitions.py`）：momentum / reversal / volatility / volume_ratio。
   因子值在 bar[i] 只用 `close[:i+1]`，杜绝前视；与 bars 一一对齐，算不出即 `None`。
2. **IC/IR**（`analysis.py`）：Spearman 秩相关（纯 Python，无 scipy 依赖），
   IC = 因子(t) 与未来 h 根收益的秩相关。
3. **分层回测**：按因子值分 N 层，看各层未来收益单调性（只做统计，不撮合、不算净值）。
4. **滚动样本外**：逐窗口算 IC，输出 `ic_series` / `ir` / 正比例，回答「IC 是否只在某段成立」。

API：`/api/factor/factors|ic|layered|oos|report`，取数复用回测的 `_strict_backtest_klines`
三级语义（503/404），计算走 `to_thread`。

## 关键设计决策（对齐项目哲学）

- **失败显性**：样本不足 / 参数非法 / 未知因子，各端点返回 200 + 响应体 `error` 字段，
  不返回 0 冒充结论；一页式报告里任一项失败只在自己那项带 error，不整份清空。
- **常数退化检测**：等比价格序列里 momentum 与未来收益真值都是常数，浮点残差排名会随机出
  正负号。引擎用相对极差阈值 `1e-6` 判退化并报 error（等比序列实测相对极差 `2e-15`，
  凸序列 `0.84`，区分度充分）。这是本轮实测发现的真实陷阱，不是假想问题。
- **不排序、不标最优**：分层按分位顺序原样返回，IC 全量序列保留，引擎不给「最佳因子」。
- **零新增依赖**：Spearman 用平均秩 + Pearson 手写实现。

## 测试

- `tests/test_factor.py` 15 条：因子对齐/无前视、参数校验、Spearman 正确性、
  IC 方向、常数退化、分层单调、OOS 序列、报告逐位一致。
- `tests/test_factor_api.py` 6 条：路由接线、报告三段结构、失败显性、无 K 线 404。
- 内核护栏 `-m kernel_guard`：5 passed，未破坏。

## 明确边界

- 因子回测是**统计检验**，未扣手续费/滑点，不等于可实现收益（已在返回 `note` 里写明）。
- 未开放自定义因子函数注入（等同无沙箱执行口）；`register()` 仅供内核扩展。
- 未做 web 端 UI（属 Phase2-C，前端接入）。

## 待办

- Phase2-B：agent 工具扩容 + 调用审计（并行代理进行中）。
- Phase2-C：前端接入因子页 + agent 审计展开。
