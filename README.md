# KK 量化桌面客户端

![KK 量化](docs/brand/repo-cover.png)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)](CHANGELOG.md)
[![Tauri](https://img.shields.io/badge/Tauri-2.x-24C8DB.svg)](https://v2.tauri.app/)
[![Vue](https://img.shields.io/badge/Vue-3-42B883.svg)](https://vuejs.org/)

> 面向量化交易员的跨平台桌面终端：在同一个窗口里完成策略开发、回测、模拟盘、实盘运行与风控台账。
>
> Tauri 2 + Vue 3 + TypeScript + Vite 5

- 产品主页：<https://www.kkquant.com>
- 安装包下载：<https://gitee.com/qink3636/kkquant-releases/releases>
- 问题反馈：<https://gitee.com/qink3636/kkquant-desktop/issues>

## 功能概览

- **策略开发**：一句话生成策略草稿，或从内置模板起步；草稿 → 发布 → 运行的状态机与版本回滚集中管理
- **回测与分析**：本机 backtrader 跑历史行情，输出收益 / 回撤 / 夏普 / 胜率与逐笔明细，另有参数扫描、组合回测与过拟合检测
- **模拟盘 / 实盘**：先在纸面账本验证，再走本机交易通道运行；通道未就绪时引擎侧 fail-closed 拒绝启动
- **风控与台账**：限额、兜底强平与三档告警前置拦截，每条建议的去向与 T+5 结算可追溯
- **两种会话模式**：单机模式不绑定账号、断网可用、数据只留本机；在线模式接云端算力、托管与多端同步
- **本机智能体**：内置 `agent-core`，用自然语言查诊断、列策略、生成草稿、跑回测（模型由用户自备，BYOK）

### 原生能力（桌面端）

- 系统托盘（状态指示 + 右键菜单）
- 全局快捷键（Alt+1~8 切换模块）
- 自动更新（启动静默检查 + 灰度）
- 加密存储（stronghold / keyring，登录 token 与敏感配置）
- 离线检测、文件导出、剪贴板
- Rust 侧 HTTP（绕过浏览器 CORS）
- 随包分发的本机 Python 运行时与量化引擎（单机模式免安装）

## 多端协作：桌面客户端 / 网页控制台 / 移动端

同一套账号与数据模型下有三种形态，按「在哪干活」分工：

| 端 | 定位 | 主要能做什么 | 边界 |
| --- | --- | --- | --- |
| 桌面客户端（本仓库） | 主工作台 | 策略开发、回测、模拟盘、实盘运行、风控强平、复盘台账、渠道与账户管理 | 单机模式零出网；实盘与强平需打赏解锁 |
| 网页控制台（kk-vue） | 管理后台 | 策略 / 回测 / 实例管理、风控规则、投研工作台、AI 创作、引擎运维、用户与权限 | 面向服务端，不代管本机引擎 |
| 移动端（kk-app） | 随身监控 | 监控工作台、策略列表、运行状态、持仓、预警、消息；云端策略启停 | 以查看为主，不新建策略、不改参数、不下单 |

三端共用同一批接口：在线模式下桌面端与网页控制台读写同一份服务端台账，改完另一端立即可见；移动端与网页端走同一个网关。下面截图均来自同一套本地环境（网关 `:9999` + 本机量化引擎），不是示意图。

### 网页控制台（kk-vue）

Vue 3 + Element Plus 的后台控制台，侧重「一个人管很多策略与实例」。左侧按 策略研发 / 研究分析 / 实盘交易 / 引擎运维 / 报告绩效 / 风控合规 / 设置中心 分组，顶部可随时切换「模拟 / 实盘」视角。

- **策略与回测**：策略列表（草稿 / 已发布 / 运行状态）、回测任务（执行状态与净值）、交易流水（逐笔委托、成交价与通道）
- **实盘运营**：监控看板（盈亏归因与下一步建议）、实盘监控驾驶舱（总资产 / 今日盈亏 / 告警流）、交易通道（FQGate / guling-trader 就绪状态与阻断原因）
- **研究与风控**：投研工作台（行情中心 / 基本面 / AI 助手）、智能创作（AI 生成策略、投研分析、代码修复三个入口）、风控规则（预置规则、优先级与启停状态）、引擎监控（RSS 重连、gRPC 流、信号分布）

![网页控制台 - 登录](docs/screenshots/vue-01-login.png)

![网页控制台 - 首页量化驾驶舱](docs/screenshots/vue-02-home.png)

![网页控制台 - 量化开发工作台](docs/screenshots/vue-03-dev-studio.png)

![网页控制台 - 策略管理](docs/screenshots/vue-04-strategy.png)

![网页控制台 - 回测任务](docs/screenshots/vue-05-backtest.png)

![网页控制台 - 交易流水](docs/screenshots/vue-06-trade-flow.png)

![网页控制台 - 监控看板](docs/screenshots/vue-12-dashboard.png)

![网页控制台 - 实盘监控驾驶舱](docs/screenshots/vue-07-cockpit.png)

![网页控制台 - 风控规则](docs/screenshots/vue-08-risk-rule.png)

![网页控制台 - 投研工作台](docs/screenshots/vue-09-research.png)

![网页控制台 - 智能创作](docs/screenshots/vue-10-ai-studio.png)

![网页控制台 - 引擎监控](docs/screenshots/vue-11-engine-monitor.png)

### 移动端（kk-app）

uni-app（Vue 3）一套代码覆盖 H5 / 微信小程序 / App，黑金量化主题，专门给「不在电脑前」的场景：看结论、收提醒，不干重活。

- **登录**：账号 / 手机号两种方式，登录前就能改服务器地址（换网络、连局域网后端时不用重新打包）
- **监控工作台**：今日盈亏、累计盈亏、账户净值、信任等级与待处理事项；走势与桌面端在线模式同源
- **策略中心**：按 全部 / 运行中 / 已停止 / 异常 分组；手机端只启停云端策略，本机策略仅展示状态
- **运行状态**：引擎 CPU / 内存 / 运行时长、运行 / 异常 / 总实例数、净值曲线（回测基准对照）
- **边界写死在页面上**：不新建策略、不改参数、不下单；紧急平仓需二次确认且不可逆，真正执行仍由桌面端通道与风控完成

![移动端 - 登录](docs/screenshots/app-01-login.png)

![移动端 - 监控工作台](docs/screenshots/app-02-home.png)

![移动端 - 策略中心](docs/screenshots/app-03-strategy.png)

![移动端 - 运行状态](docs/screenshots/app-04-monitor.png)

## 详细功能说明

以下为桌面客户端（本仓库主体）逐模块说明，左侧活动栏固定为「工作台 / 策略开发 / 回测 / 策略监控 / 模拟盘 / 策略运行 / 风控强平 / 复盘 / 深度分析 / 账户管理 / 渠道管理 / 设置」，右侧常驻「策略智能体」对话面板，可随时收起。

页面顶部的链路指示（环境自检 → 写策略 → 跑回测 → 账户准备 → 运行监控）直接对应下面各模块，绿灯表示该环节已就绪。

### 1. 工作台

首屏只放「今天要决定的事」：待处理建议、持仓风险、策略库与最近复盘，顶部状态条显示行情连接、执行通道会话数与当前信任等级（如 L2 表示不下真钱）。

- 一键发起与策略智能体的对话，或使用快捷指令（写一个策略 / 检查我的持仓风险 / 解释今日信号 / 优化回测参数）
- 数据全部来自本机 `quant-desk` 数据库；行情不可用时显示「不可用」而不显示任何价格
- 底部明示：建议、持仓、回测都是本机数据，实盘下单仍需通过风控闸门与二次确认

![工作台](docs/screenshots/04-workbench.png)

### 2. 策略开发

策略库的唯一入口，只做「列表 + 新增 + 发布 + 删除 + 版本回滚」，不堆参数面板与代码编辑器。

- **一句话生成**：输入自然语言描述，由策略智能体落成草稿（可澄清追问，不联网调模型时用本机模板）
- **状态机**：草稿（draft）不可运行 → 发布（verified）后才能启动 → 模拟运行（simulating）/ 实盘运行（live）；停用（stopped）只能回到草稿
- **版本**：每次发布生成版本号，可回滚到历史版本；列表直接显示来源（一句话 / 模板）与标的
- 未发布策略在列表里会明确标注「草稿（未发布）」，运行按钮不可用

![策略开发](docs/screenshots/05-strategy-dev.png)

### 3. 回测

本机 quant-desk 完成数据与计算：行情走 FQGate，回测内核为 backtrader；算不出来的指标显示「判不了」，不补 0。

- **单策略回测**：选策略与 K 线根数（默认 365），输出累计收益、最大回撤、夏普、胜率、成交笔数与期末权益
- **稳健性检测**：参数扫描、组合回测（多标的 + 代码/权重）、过拟合检测
- **历史记录**：同一策略的每次回测都留档，方便对比参数改动前后的差异
- **运行位置**：单机模式锁定「本机」；在线模式可选云端，但需先转存策略并订阅云端算力

![回测](docs/screenshots/06-backtest.png)

### 4. 策略运行

把已发布的策略真正跑起来，模拟与实盘共用一套实例列表。

- **模拟运行**：走本机纸面账本，成交与持仓同步显示在「模拟盘」页
- **实盘运行**：只支持白名单通道（`FQGate` / `guling-trader`），通道未就绪、策略不存在或重复运行都会被引擎直接拒绝（fail-closed），不会伪装成成交
- **紧急处置**：一键全停、一键全平、全部撤单、收紧风控，操作留审计记录
- **实例操作**：详情、手动执行一个交易周期、停止、删除；可按模拟 / 实盘 / 全部筛选
- 实盘与风控强平属于高风险能力，需在设置页完成「支持作者」后输入兑换码解锁，引擎侧复核，不只是界面开关

![策略运行](docs/screenshots/07-runs.png)

### 5. 策略监控

只看「正在跑的实例」：状态、持仓、信号与异常事件、最近执行。默认只列运行中，需要回看时把筛选切到「全部实例 / 已停止」。

- 每 15 秒自动刷新，可手动刷新；模式筛选跟随顶部「模拟盘 / 实盘」开关
- 策略库浏览与发布在「策略开发」，启停在「策略运行」，本页不重复这些操作

### 6. 模拟盘

本地纸面账本（`quant-desk` 的 `paper_account`），不碰任何券商通道，页面上没有任何「直接下单」按钮。

- 账户卡片：初始资金、可用资金、持仓成本、占用比例、模拟交易天数
- 持仓表：数量、可用（T+1 后解冻）、成本、市值
- **可转实盘门槛**：模拟满 20 个交易日 **且** 回测胜率达标才放行，两个条件都写在页面上，不达标显示「还不行」及原因
- 收益结算每次推进一个交易日，只结算到交易日 T+1，不下任何真实委托

![模拟盘](docs/screenshots/08-paper.png)

### 7. 风控强平

规则口径与系统级兜底平仓一致；未解锁时只展示锁定卡，解锁后由引擎每 30 秒扫描一次持仓。

- 可开关风控、调整规则（限额 / 回撤 / 集中度等），保存后由引擎执行
- 手动「一键全部强平」，并保留风控事件时间线，便于事后复盘
- 所有处置都在本机完成，不依赖云端是否可达

![风控强平](docs/screenshots/11-risk.png)

### 8. 复盘 · 台账

每条建议从提出到结算都留档，解决「当时为什么这么做、后来怎么了」。

- 盘后复盘卡 + 本周「说过 vs 做过」对比（建议数、确认/拒绝、直下单、胜率）
- 列表可按日期、状态、标的筛选，行内可下钻详情，查看证据链与后续走势
- **没有结算结果就显示「待结算」**，绝不显示 0 或空白；每个数字都标注来源与时间

![复盘台账](docs/screenshots/09-ledger.png)

### 9. 告警中心

三档分流，避免所有通知都来抢注意力：

- **P0 打断**：置顶红色横幅，未确认前一直可见
- **P1 进中心**：正常列表，可逐条确认
- **P2 进简报**：折成一行，不占版面
- 巡检引擎每 30 秒评估一次规则；同一规则（规则 + 标的 + 级别）的重复触发会折叠成一个事件并显示折叠前条数
- 「空」与「读不到」严格区分：读取失败就报错，不显示「暂无告警」

![告警中心](docs/screenshots/10-alerts.png)

### 10. 账户管理

数据源跟随会话模式，不做「两边各写一份」：

- **单机模式**：读本机引擎的账户列表（guling-trader 账号序号 slot），资金取本机模拟盘账本
- **在线模式**：读服务端账户台账，与网页端同一套数据，改完另一端立刻可见
- **在线但服务端不可达**：回退本机数据，并在页头显著标注「未与服务端同步」及原因，不假装已同步
- 支持多账户新增 / 编辑 / 删除 / 切换，以及离线补单队列（待补单、跳过、同步回执）

![账户管理](docs/screenshots/12-accounts.png)

### 11. 渠道管理

一眼看清「钱从哪来、单从哪发」：

- 行情通道（FQGate）与本机交易通道（FQGate / guling-trader）的就绪状态
- 每条阻断原因都配可执行的修法，例如「交易端未登录」「PreGate 未启用」
- 在线模式下优先展示服务端探测结果（与网页端同一套），服务端不可达时回退本机探测并标注

![渠道管理](docs/screenshots/13-channels.png)

### 12. 设置

只放真正需要配置的项，低频能力收进「高级设置」默认折叠。

- **模式**：显示当前为单机 / 在线，一键切换（切换逻辑见下节）
- **AI 模型**：BYOK，自填接口地址、密钥与模型名，可测试连通性；不配置也能用本机模板与回测
- **本机运行环境**：Python 与依赖检测、一键修复、环境安装向导
- **外观**：亮 / 暗 / 跟随系统
- **高级设置**：服务端渠道、接入令牌、工具执行模式
- **支持作者**：查看收款码，打赏后输入兑换码解锁实盘与风控强平

![设置](docs/screenshots/14-settings.png)

### 13. 深度分析（在线模式）

调用云端 AI Team 做多角色辩论，输出可导出的决策报告。属于账号 + 云端能力，单机模式下入口灰显并说明原因。

### 14. 策略智能体（本机对话）

右侧常驻面板，内置 `agent-core` 与 12 个**只在本机**的工具：

| 分组 | 工具 |
| --- | --- |
| 本机诊断 | `local.diagnose`、`market.health`、`trust.status_local` |
| 行情与账户 | `position.local`、`risk.overview`、`paper.summary_local` |
| 策略与回测 | `strategy.list_local`、`strategy.templates_local`、`strategy.draft_local`、`backtest.run_local` |
| 分析与台账 | `ai.predict_local`、`advice.list_local` |

- 工具只打本机 `127.0.0.1:18788`，不会请求云端 MCP；未注册的工具名会明确报「单机模式没有工具 X」，不会偷偷改走网关
- 模型由用户自己配置与付费（BYOK），本软件不代管额度

## 单机模式与在线模式

启动先停在模式选择页，两张卡与下方对比表把差别写在明面上，随时可在设置页切换。

![模式选择](docs/screenshots/01-entry.png)

| 维度 | 单机模式 | 在线模式 |
| --- | --- | --- |
| 账号 | 不需要，打开即用 | 需登录（用户名 / 密码） |
| 本机完整流程 | 免费：策略开发 → 回测 → 模拟盘 → 复盘 → 导出 | 同样免费（登录后也用本机引擎） |
| 策略与数据存哪 | 本机文件数据库（`.quant-desk`） | 可存云端，也可只留本机 |
| 策略在哪运行 | 只在本机（本地 Python 引擎） | 本机免费；云端运行需订阅 |
| 云端算力 / 云端回测 | 不可用（本机回测同等可跑） | 付费订阅，免费档不送云端额度 |
| 关机托管 / 手机远程 | 不可用 | 付费订阅（托管能力） |
| 断网可用 | 完全可用 | 登录与云端能力不可用，本机仍可用 |
| 数据同步 | 不自动上传 | 可显式转存到云端，不自动上传 |

### 单机模式（STANDALONE）

- 打开即用，不绑定账号；本机引擎随客户端拉起，策略、回测、模拟盘、台账全部在本机完成，**零出网**
- 适用：只想本地研究、网络受限、不愿把策略放到云上的用户
- 灰显入口（点了会说明原因，不会消失）：社区、策略市场、支付 / 提现、云端运行、云端回测、深度分析
- 实盘与风控强平在本机通道执行，但需打赏解锁；通道未就绪时引擎 fail-closed 拒绝

![单机模式首页](docs/screenshots/02-standalone-home.png)

经典单机首页把「诊断 → 建策略 → 回测 → 模拟盘 → 导出 HTML 报告」做成一条可点击的三步闭环，引擎未连接时会给出环境自检与一键修复入口。

![单机模式经典首页](docs/screenshots/03-standalone-classic.png)

### 在线模式（ONLINE）

- 登录后本机流程依然免费；**云端算力、云端托管、手机启停云端策略属于付费订阅**
- 策略可显式「转存到云端」；转存需本人确认，不会静默上传。云端运行还要求策略已是 `cloud_linked` 状态
- 账户、渠道等页面改读服务端数据，与网页端共用同一套台账；服务端不可达时回退本机并明确标注「未同步」
- 适用：需要多端接续、关机托管、远程启停或云端算力重的用户

### 怎么切换

- **首次启动**：在模式选择页点对应卡片（见上方截图）
- **运行中切换**：设置 → 当前模式 → 「切换模式」
- **在线 → 单机**：会先弹确认（本机策略与数据保留，云端策略不再显示，手机远程监控失效），确认后清理 token 与账号归属；重新登录即可回到在线模式，不会自动删除任何数据
- **单机 → 在线**：走登录；登录成功后会话切为在线，本机数据仍在原处

## 技术栈

| 层 | 选型 |
| --- | --- |
| 容器 | Tauri 2（Rust） |
| 前端框架 | Vue 3 + TypeScript + Pinia + Vue Router |
| 构建 | Vite 5 |
| UI | Element Plus + 设计令牌（亮 / 暗双主题） |
| 图表 | ECharts / vue-echarts |
| 本机引擎 | Python + backtrader + FQGate（随安装包分发） |
| 测试 | Vitest + @vue/test-utils（前端）、Vitest（agent-core） |
| 本地智能体 | `packages/agent-core`（`@kk/agent-core`，源码引入，无构建步骤） |

## 快速开始

**前置要求**：Node ≥ 22.13、pnpm ≥ 10、Rust stable，系统依赖见 [Tauri 2 Prerequisites](https://v2.tauri.app/start/prerequisites/)。

```bash
pnpm install          # 安装依赖
pnpm dev              # 仅前端，http://localhost:5183
pnpm dev:tauri        # 桌面端（含 Rust 编译）
pnpm type-check       # 类型检查
pnpm lint:check       # 代码规范检查
pnpm test:run         # 单元测试
```

环境变量：复制 [.env.example](.env.example) 为 `.env.local` 后按需修改，不要提交。

默认网关地址为 `http://localhost:9999`，可在客户端的网关设置里修改；`VITE_PROXY_TARGET` 只影响 `pnpm dev` 的代理目标。

## 目录结构

```
src/
├── views/           # 业务视图（agent 个人端 + quant 各模块 + relay + 系统管理）
├── components/      # 布局组件 + 业务组件（含 agent 对话卡片）
├── composables/     # 组合式函数（原生能力 + 量化流 + 轮询/缓存）
├── stores/          # Pinia（app / user / cache / desktop / trading-mode ...）
├── router/          # 动态路由（权限驱动）
├── directives/      # v-permission 权限指令
├── styles/          # tokens.scss 设计令牌（亮/暗双主题）
├── api/             # 接口层（axios + tauri-adapter + 本机 quant-desk）
└── config/          # server.ts（平台感知 fetch）、capabilities.ts（模式能力矩阵）等

packages/agent-core/ # 本地智能体内核（@kk/agent-core，源码引入）
src-tauri/           # Rust 侧：commands / capabilities / runtime / 打包配置
docs/screenshots/    # README 截图
scripts/             # 图标生成、离线运行时准备、同步探针等
public/              # 内置帮助文档与静态资源
```

## 构建安装包

```bash
pnpm build:tauri   # Windows: msi / nsis；macOS: dmg / app
```

构建前需要准备两样不入库的内容：

1. **离线 Python 运行时与 wheels** —— `src-tauri/resources/python/3.11.9`、`src-tauri/resources/wheels`、`resources/wheels-extra/`，以及 `resources/libsodium-26.dll`。可用 [scripts/prepare-offline-runtime.ps1](scripts/prepare-offline-runtime.ps1) 准备或在私有构建流水线中同步。
2. **量化引擎源码** —— `src-tauri/tauri.conf.json` 的 `bundle.resources` 引用了 `../../../python-services/quant-desk/`，开源仓不含该目录，私有构建时放在同级 `apps/python-services/quant-desk/` 下即可。

缺少上述内容时 `tauri build` 会在打包阶段失败，`pnpm dev` / `pnpm dev:tauri` 不受影响（本地引擎缺失时桌面端走远程网关）。

## 签名与发布

签名密钥与证书的准备工作见 [src-tauri/SIGNING.md](src-tauri/SIGNING.md)。要点：

- updater 公钥已写入 `src-tauri/tauri.conf.json` 的 `plugins.updater.pubkey`，私钥**不入库**
- Windows 代码签名证书、macOS Developer ID 证书与公证凭据均通过环境变量注入，不提交
- 发布流程：本地或私有流水线构建 → 产物上传到发布仓 [kkquant-releases](https://gitee.com/qink3636/kkquant-releases/releases) → 更新 `desktop-latest.json` 更新清单

需要用到的签名相关环境变量：

| 变量 | 用途 |
| --- | --- |
| `TAURI_SIGNING_PRIVATE_KEY` / `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | updater 签名 |
| `WINDOWS_CERTIFICATE` / `WINDOWS_CERTIFICATE_PASSWORD` | Windows 代码签名 |
| `APPLE_CERTIFICATE` / `APPLE_CERTIFICATE_PASSWORD` / `APPLE_ID` / `APPLE_ID_PASSWORD` / `APPLE_TEAM_ID` | macOS 公证 |

## 开源范围说明

本仓库是客户端的**源码发布仓**，包含前端全部业务视图、`agent-core` 本地内核、Rust 侧命令与打包配置。以下内容不在本仓库中：

- 服务端（网关、行情、交易、风控、调度等）
- 量化引擎 Python 源码与打包用的运行时 / wheels（见上节）
- 签名私钥、证书、CI Secret、部署凭据
- 内网配置与真实账户信息

因此「自行构建出可运行客户端」需要自备网关服务或按上文补齐资源；仅阅读、二次开发前端与桌面壳不受影响。

## 贡献

- 参与方式与开发约定见 [CONTRIBUTING.md](CONTRIBUTING.md)
- 行为准则见 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 安全问题请按 [SECURITY.md](SECURITY.md) 私下联系，不要开公开 Issue
- 版本变更见 [CHANGELOG.md](CHANGELOG.md)

## 许可证

本项目基于 [MIT](LICENSE) 许可证开源，Copyright (c) 2026 KK 量化。
