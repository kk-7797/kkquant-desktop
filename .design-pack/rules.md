# k-desktop-unified — 存量项目增量建页规矩 (.design-pack/rules.md)

1. **复用优先**：先查 `.design-pack/host-components.md` 和宿主 UI 库（Element Plus / UI），不重复造轮子。
2. **遵守通用 B 端手艺**：依然遵守单页唯一 Primary 主按钮、金额等宽右对齐、数据页配骨架屏与空状态、禁止 AI 廉价紫渐变与 Emoji 图标。
3. **增量沉淀**：验收中发现本仓库特有习惯，直接追加到本文件，越用越顺手。

## 本仓增量（KK 设计体系，2026-12-07）

4. **三主题同时成立**：`ink / dark / light` 必须一起验证；`data-trading-mode="SIM|LIVE"` 的切换样式不得被新样式覆盖。
5. **前缀唯一**：`--kk-*` 是唯一令牌前缀；`beginner.css` 的 `--bk-*` 为历史遗留，新页面不得引用，也不得新增。
6. **Element Plus 只在令牌层映射**：`--el-*` 只在 `src/styles/tokens.scss` 维护，组件内禁止直用 EP 出厂色（`#909399`、`#67c23a`、`#e6a23c`、`#f56c6c`、`#303133`）。
7. **涨跌与状态分开**：涨跌只用 `--kk-finance-up`（红）/ `--kk-finance-down`（绿）；状态用 `--kk-color-success` / `--kk-color-danger`；`--kk-up` / `--kk-down` 冻结，禁止新增使用。
8. **毛玻璃降级**：透明窗口与 `backdrop-filter` 必须提供 `@supports not (backdrop-filter: blur(1px))` 降级。
9. 通用 8 条见 `D:\IdeaProjects\kk-design-system\docs\ai-rules.md`。