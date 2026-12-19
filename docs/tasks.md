# 可认领任务

这里的每一条都不需要理解整套架构，克隆下来就能动手，也都已经在 Issues 里建好（带 `good-first-issue` 标签，点标题右侧的编号即可跳转）。想认领就直接提 PR，描述第一行写 `Task: T1`；想先讨论就在对应 Issue 下留言。

复杂度按 ✅ 递增：✅ 纯文档，✅✅ 纯前端，✅✅✅ 需要跑本机引擎。

## T1 · 英文 README ✅ ｜ [#IKX0S5](https://gitee.com/qink3636/kkquant-desktop/issues/IKX0S5)

**背景**：仓库目前只有中文 README，镜像到 GitHub 或给海外同行看时缺一个入口。

**要做**：新增 `README.en.md`，与中文版对齐六节——首屏定位、为什么再做一版（取舍）、它接什么（kkdate 行情网关 / KKTrade 本机交易网关·限价单，`fqgate` 为兼容别名 / backtrader 回测 / quant-desk 编排风控）、下载与安装、开源范围、免责声明。术语按行业习惯（backtest / paper trading / live trading / fail-closed），不要逐字机翻。注意：`guling-trader` 自 2.0.1 起已停用，不再作为接入能力写入英文 README。

**约束**：截图复用 `docs/screenshots/*`，不新增图片；中英文顶部互加语言切换（`[English](README.en.md)` / `[简体中文](README.md)`）；下载链接指向同一个 Release，文件名保持原样（含中文）。

**验收**：两版顶部都有语言切换、所有链接可点开、PR 里附一小段中英对照。

## T2 · Gitee 与 GitHub 的 Issue 模板对齐 ✅ ｜ [#IKX0S8](https://gitee.com/qink3636/kkquant-desktop/issues/IKX0S8)

**背景**：`.github/ISSUE_TEMPLATE/` 下已有 `bug_report.yml`、`feature_request.yml`、`task.yml` 三个结构化表单，但 `.gitee/ISSUE_TEMPLATE.md` 还是早期的单文件通用模板，从 Gitee 侧反馈的人拿不到「复现步骤」「环境」这些关键项。

**要做**（二选一）：把 `.gitee/ISSUE_TEMPLATE.md` 拆成与 GitHub 侧等价的三个 Markdown 模板（放 `.gitee/ISSUE_TEMPLATE/`）；或保留单文件但内嵌三段结构并在开头写清选择方式。

**约束**：必填项与 GitHub 侧一致（版本号、系统与 WebView 版本、复现步骤、期望与实际、日志片段）；加一句「本仓库不接受与实盘收益相关的提问」；不改 `.github/` 下现有文件。

**验收**：Gitee 点「新建 Issue」能看到模板，字段与 GitHub 版对齐（附两张对照截图）。

## T3 · README 与 `docs/features.md` 一致性校对 ✅ ｜ [#IKX0SA](https://gitee.com/qink3636/kkquant-desktop/issues/IKX0SA)

**背景**：README 写「完整的 14 个模块逐页说明」，`docs/features.md` 也补了 7 项导航与页签聚合的映射表。文档随代码迭代很容易对不上：模块数变了、标题改了导致锚点失效、截图引用了不存在的文件。

**要做**：校对并直接修掉不一致，至少覆盖——README 声称的模块数 vs `docs/features.md` 里 `### 1.`～`### 14.` 的实际编号；所有 `docs/screenshots/*.webp` 引用逐条确认文件存在；所有相对链接与锚点可点开；README「它接什么」表格与 `docs/channels.md`、`quant-desk/src/quant_desk/trading/specs.py` 的通道一致（桌面端只暴露 KKTrade，兼容码 `fqgate`；`guling` 已停用仅读历史，`qmt` / `paper` 协议已定义但桌面端不可选）。

**验收**：PR 里用「原文 / 实际 / 改后」三列对照列出改动。

## T4 · 亮色主题下表格对比度不足 ✅✅ ｜ [#IKX0SD](https://gitee.com/qink3636/kkquant-desktop/issues/IKX0SD)

**背景**：切到亮色主题后，回测历史表格、持仓表格的表头背景与行分隔线相对背景偏弱，长表格容易串行。

**位置**：`src/styles/index.scss` 的 `.el-table` 相关段落（表头背景、`border-color`、斑马纹），色值来源在 `src/styles/tokens.scss` 的亮色令牌——注意那里目前没有 table 专项令牌，动手前先确认变量落在哪一层。

**约束**：只改亮色（`:root` / `html.light`），暗色主题像素级不变；表头与表头背景、正文与斑马纹的对比度做到一眼分清行。

**验收**：亮 / 暗各截一张（回测历史表格页即可），暗色截图与改动前一致；改动只涉及样式文件。

## T5 · `.env.example` 注释与截图 alt ✅ ｜ [#IKX0SI](https://gitee.com/qink3636/kkquant-desktop/issues/IKX0SI)

**背景**：两处小坑——`.env.example` 只有变量名没有说明，新用户不知道该填什么；README 里截图没写 alt，读屏软件和图片加载失败时全是空白。

**要做**：`.env.example` 每个变量加一行注释（用途、取值示例、是否必填、留空时的默认行为，例如网关地址默认 `http://127.0.0.1:17281`）；README 全部 `![](...)` 补有意义的 alt（如「回测结果：净值曲线与指标卡」），不要写「截图1」；顺手核对 README 目录锚点。

**验收**：`git grep -c '!\[' README.md` 与带 alt 的数量一致；每个变量都有注释；目录每个锚点都能跳到对应小节。

## 进阶任务（需要熟悉项目后再动）

| 编号 | 任务 | 为什么值得做 |
| --- | --- | --- |
| A1 | 只读 Web 演示：把回测结果导出成静态页 | 免安装就能看懂产品长什么样，是新访客最短的路径 |
| A2 | 通道阻断诊断的可视化：把 `blocker_codes` 映射成人话 | `docs/channels.md` 已有完整阻断表，前端只差一层文案 |
| A3 | macOS 签名与公证的构建文档 | 目前只有 Windows 包，macOS 用户占比不低 |
| A4 | 策略模板的导入 / 导出格式规范 | 路线图里已列，先定格式比先写代码重要 |
| A5 | 台账（复盘台账）的 CSV 导出 | 用户拿到数据才能自己做二次分析 |
