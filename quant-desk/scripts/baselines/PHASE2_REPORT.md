# Phase 2 · 研究能力补强落地报告

## 三条支线

### A · 因子工具链（新建 `factor/` 纯函数模块）
- 内置因子：momentum / reversal / volatility / volume_ratio，因子值只用当根及之前数据（无前视）。
- IC/IR：Spearman 秩相关，纯 Python 实现（零新依赖）。
- 分层回测：按因子值分 N 层看未来收益单调性（只统计、不撮合、不算净值）。
- 滚动样本外：逐窗口 IC 序列 + IR + 正比例。
- API：`/api/factor/factors|ic|layered|oos|report`，取数复用回测三级语义（503/404），计算走 `to_thread`。

**实测发现并修复的真实陷阱**：等比价格序列里 momentum 与未来收益都是常数，浮点残差
排名会随机出正负号（实测相关 -0.30，纯噪声）。引擎加相对极差阈值 `1e-6` 判退化并报 error
（等比序列相对极差 2e-15，凸序列 0.84，区分度充分）。这是「失败必须显性」的落实，不是假想问题。

测试：因子 15 + API 6 = 21 条全过；内核护栏 5 条全过。详见 `PHASE2_A_REPORT.md`。

### B · Agent 工具扩容 + 调用审计
- 白名单 11 → 14：新增 `draft_strategy`（策略草稿，标注需人工审阅）、`explain_backtest_diff`
  （两次回测差异归因，缺数据说"判不了"）、`ledger_summary`（台账摘要，待结算显性）。
- 全部只读/分析类，游客态仍锁、幻觉工具仍拒、下单仍需用户确认闸门。
- 调用审计：`ToolCall.evidence`（可选字段，5 参构造向后兼容）记录数据来源
  （`local:strategy_template` / `fqgate:klines+kernel:backtest` / `trader:orders_filled+position/advice:outcomes`）。
- **补了代理遗漏的一处**：`core.py` 的 `_chat_result` 跨进程重建 ToolCall 时未转发 evidence，
  已补上并加 http 往返测试锁定——否则拆分部署时「每次输出可追到数据来源」会失效。

测试：agent 四文件 + core = 34 条全过。

### C · 前端接入
- `LocalToolCall` 加 `evidence` 字段；单机对话页工具调用改为可展开核对数据来源（原生 `<details>`，
  亮/暗令牌自适应，失败也照样展开）。
- 新增因子 API 模块 `src/api/modules/factor.ts` + 因子研究页 `src/views/quant/factor/index.vue`，
  作为「量化策略 → 因子研究」tab 接入，三段报告各自失败显性。
- `isFactorError` 排除空 error（否则界面显示「判不了：」空白）。

测试：`vue-tsc` EXIT 0；factor spec 4 条过。

## 验证汇总
- 后端 Phase1+2 核心合并：`55 passed`
- 内核护栏：`5 passed, 3 skipped`
- 前端类型检查：`vue-tsc` EXIT 0
- 前端全量：后台运行中（结果见会话）

## 边界与排除
- 因子回测是统计检验，未扣费/滑点，不等于可实现收益（已在返回 note 与 UI 写明）。
- 自定义因子函数注入未开放（等同无沙箱执行口）；`register()` 仅供内核扩展。
- 未动交易链路（状态机 / fail-closed / 回环白名单 / 双门槛 / backtrader 撮合 / T+5 台账）。
- 未 git commit（用户未要求）。
