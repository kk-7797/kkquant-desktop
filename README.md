# KKQuant · 桌面客户端

> **授权说明**：本软件为**闭源免费软件**，安装包可免费下载使用（含个人与企业内部使用），
> 无需授权码或解锁码；**不提供源代码**，禁止反向工程、反编译、二次分发、转售或托管运营。
> 历史版本（≤ v2.0.1 为 MIT；其后的 PolyForm Noncommercial 1.0.0 版本）已授予的权利不受影响。
> 官方下载页：[kkquant-releases](https://gitee.com/qink3636/kkquant-releases)。
> 完整条款见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

![KKQuant](docs/brand/repo-cover.png)

[![License: KK Freeware 1.0](https://img.shields.io/badge/License-KK%20Freeware%201.0-blue.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-2.0.7-blue.svg)](CHANGELOG.md)
[![Tauri](https://img.shields.io/badge/Tauri-2.x-24C8DB.svg)](https://v2.tauri.app/)
[![Vue](https://img.shields.io/badge/Vue-3-42B883.svg)](https://vuejs.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20x64-lightgrey.svg)](#下载与安装)

**本地优先的量化交易终端。** 策略开发 → 回测 → 模拟盘 → 实盘 → 复盘台账，在同一个窗口里走完。

2.0.1 起职责拆成三份：客户端只负责**策略运行**，行情统一走本机 **kkdate**（默认 `:8787`），实盘下单统一走本机 **kktrade**（默认 `:17800`），回测内核是 **backtrader** —— 都是本机进程，不经过任何中转服务。

默认 **单机模式业务数据不出网**：策略、行情、回测、账本全部留在本机文件库，断网照常可用。客户端仅在启动时请求一次固定版本清单用于更新检查，不携带账号或业务数据。需要策略转存云端、云端托管实例、手机远程时，再切到在线模式。

Tauri 2 + Vue 3 + TypeScript，安装包随带 Python 运行时，双击即用。

[下载安装](#下载与安装) · [功能详解](docs/features.md) · [官方下载页](https://gitee.com/qink3636/kkquant-releases) · [安装包 Release](https://gitee.com/qink3636/kkquant-releases/releases) · [问题反馈](https://gitee.com/qink3636/kkquant-releases/issues)

![回测](docs/screenshots/06-backtest.webp)

<details>
<summary>1.0.48 实机截图（回测结论 / 工作台本机账本 / 运行大屏 / 复盘台账）</summary>

| 回测 · 收益与成交 | 回测 · 月度收益热力图 |
| --- | --- |
| ![回测结论](docs/screenshots/1.0.48-01-backtest-report.png) | ![回测指标](docs/screenshots/1.0.48-02-backtest-metrics.png) |

| 工作台 · 本机账本 | 运行大屏 · 引擎实时态 |
| --- | --- |
| ![工作台本机账本](docs/screenshots/1.0.48-03-workbench-ledger.png) | ![运行大屏](docs/screenshots/1.0.48-04-engine-monitor.png) |

| 复盘台账 · 说过 vs 做过 | 全部面板 |
| --- | --- |
| ![复盘台账](docs/screenshots/1.0.48-05-review-ledger.png) | [11 面板合集（单张长图）](docs/screenshots/1.0.48-06-overview.png) |

</details>

## 为什么还要再做一个量化终端

市面上的选择不少：vn.py 适合自己搭框架，backtrader 适合自己写脚本，各类在线平台适合不想碰环境的人。这个项目选的是另一条路——**把一个人做量化真正会散的环节，收进一个有状态机的桌面应用里**。三个取舍：

**1. 一条链路，而不是五个工具**
策略只有 `草稿 → 发布 → 模拟 → 实盘` 一条状态机，未发布的策略不能运行，改过的版本要重新发布，可以回滚。回测、模拟盘、实盘、复盘用的是同一份策略和同一份账本，不是把结果在几个工具之间来回倒。

**2. 默认不把业务数据送出去**
单机模式下没有账号、没有云端、没有埋点，本机引擎直接监听 `127.0.0.1`。这条约束落在框架层：渲染层只被允许访问回环地址（`127.0.0.1` / `localhost`），云端与自建网关改由 Rust 侧受控代理转发，目标主机必须命中白名单（本机回环、官方域名或你在设置里填的网关主机），前端传参绕不过去。启动时的更新检查只请求固定的版本清单，不上传策略、账本或机器标识。策略文件在 `.quant-desk` 里，导出靠你自己点。在线模式也不是"必须登录才能用"，登录后照样跑本机引擎；云端能力（转存、托管实例、远程）不额外收费，也不设兑换码，唯一前置是客观条件：在线模式 + 策略已转存云端。

**3. 失败必须显性**
算不出的指标显示「判不了」，读不到的数据报错而不是显示 0，行情不可用就不显示价格，交易通道没就绪时引擎 **fail-closed 直接拒绝启动**，不伪装成成交。这类细节在量化里比多一个指标重要。

## 能做什么

| 模块 | 一句话 |
| --- | --- |
| 策略开发 | 一句话生成草稿或从模板起步，发布 / 回滚 / 状态机集中管理 |
| 回测 | 本机 backtrader，收益 / 回撤 / 夏普 / 胜率与逐笔明细，另有参数扫描、组合回测、过拟合检测 |
| 模拟盘 | 本地纸面账本，20 个交易日 + 回测胜率双门槛才允许转实盘 |
| 实盘运行 | 唯一实盘通道 KKTrade（kktrade 本机网关），通道/账户未就绪即拒绝启动 |
| 云端运行 | 策略一键转存云端，运行位置可选「本机 / 云端托管实例」；云端只跑模拟，实盘仍留本机通道 |
| 风控强平 | 限额、兜底强平、三档告警（P0 打断 / P1 进中心 / P2 进简报）前置拦截 |
| 复盘台账 | 每条建议的去向与 T+5 结算可追溯，没结算就显示「待结算」 |
| 策略智能体 | 本机 `agent-core`，12 个只打本机的工具，用自然语言查诊断、跑回测；模型 BYOK |

完整的 14 个模块逐页说明（左侧 7 项并列导航 + 页签聚合的完整映射表）、网页控制台与移动端截图，见 [docs/features.md](docs/features.md)。

## 它接什么：kkdate、kktrade、backtrader

这套东西不自己造行情、也不自己造券商接口，而是把三件各司其职的本机服务拼成一条可下单的链路：

| 角色 | 用的什么 | 谁提供 | 在这套东西里的职责 |
| --- | --- | --- | --- |
| 行情数据 | **kkdate** | `D:\IdeaProjects\kkdate`（默认 `:8787`） | 快照、K 线、分时、五档；行情不可用就明确报错，**不再回退 FQGate 或 guling** |
| 实盘下单 | **kktrade** | `D:\IdeaProjects\kktrade`（默认 `:17800`） | 通道编排、账户/资金/持仓、下单/撤单/查单；本机鉴权头 `X-KK-Local-Token` |
| 回测内核 | **backtrader** | 随安装包分发的 Python 运行时 | 本机回测：收益、回撤、夏普、胜率与逐笔明细 |
| 编排与风控 | **quant-desk 引擎** | 本仓库 `quant-desk/` | 统一接口、风控闸门、告警、台账，并在通道未就绪时 fail-closed |

职责边界：

- **客户端**只负责策略开发、回测、模拟盘、实盘运行编排与复盘，不再直接连接 FQGate，也不再拉起 guling-trader。
- **kkdate** 只负责行情取数。它目前不提供 A 股证券目录、逐笔、除权除息、交易日历、登录态等 FQGate 扩展能力，客户端会明确提示「暂不支持」，不会静默换源。
- **kktrade** 只负责实盘执行。客户端内部仍保留历史通道码 `fqgate` 作为兼容别名，UI 与文档统一显示 **KKTrade**；`guling` 通道自 2.0.1 起停用。

两种开关必须同时打开才会真实写单：客户端侧 `QD_KKTRADE_ALLOW_LIVE=1`，网关侧 `KKTRADE_ALLOW_LIVE=1`。任一未开都只做 dry-run，且 dry-run 不会被当成成功回执。

首次使用需要先启动 kkdate 与 kktrade，客户端「渠道管理」页会逐条显示就绪状态与阻断原因（如"kkdate 不可达""KKTrade 通道未就绪""QD_KKTRADE_ALLOW_LIVE=false：只预演不下发"）。

## 下载与安装

源码仓库为私有仓库，**不对外公开源代码**；对外只通过公开的 [kkquant-releases](https://gitee.com/qink3636/kkquant-releases) 发布仓提供安装包。最近公开安装包为 **v2.0.6**，在 [Release v2.0.6](https://gitee.com/qink3636/kkquant-releases/releases/tag/v2.0.6) 直接下载；仓库内源码版本（v2.0.7）以 `package.json` / `Cargo.toml` / `tauri.conf.json` 三处为准，可下载产物以公开 Release 为准。

| 平台 | 文件 | 说明 |
| --- | --- | --- |
| Windows x64 | [`KKQuant_2.0.6_x64-setup.exe`](https://gitee.com/qink3636/kkquant-releases/releases/download/v2.0.6/KKQuant_2.0.6_x64-setup.exe) | 推荐，双击安装，装到当前用户目录，无需管理员权限 |
| Windows x64 | [`KKQuant_2.0.6_x64_zh-CN.msi`](https://gitee.com/qink3636/kkquant-releases/releases/download/v2.0.6/KKQuant_2.0.6_x64_zh-CN.msi) | 批量分发 / 静默安装（`msiexec /i ... /qn`） |

全部历史版本与 KKDate / KKTrade 安装包都在 [公开下载仓 Releases](https://gitee.com/qink3636/kkquant-releases/releases)，KKDate / KKTrade 最新包见 [release-20261221](https://gitee.com/qink3636/kkquant-releases/releases/tag/release-20261221)。

安装包大小与 SHA256 随对应 Release 说明公布（不在仓库里重复记录，避免与产物不一致）。

**系统要求**：Windows 10 1809 及以上（x64），WebView2 运行时（Win10/11 一般已自带）。首次启动会初始化本地量化引擎运行时，需要网络可用。

安装包未做代码签名，SmartScreen 可能提示"未知发布者"，点「更多信息 → 仍要运行」即可。客户端已接入每日启动检查与一键更新；正式发布需用 `TAURI_SIGNING_PRIVATE_KEY` 签名安装包并更新 `updates/desktop-latest.json`，否则自动安装会因签名缺失失败，可在弹窗里直接打开发布页手动下载覆盖安装。

macOS / Linux 目前没有官方安装包；源码为私有，不提供对外源码构建。

首次启动会停在模式选择页，两张卡把差异写清楚：

![模式选择](docs/screenshots/01-entry.webp)

## 单机模式与在线模式

| 维度 | 单机模式 | 在线模式 |
| --- | --- | --- |
| 账号 | 不需要，打开即用 | 需登录 |
| 本机完整流程 | 免费：策略 → 回测 → 模拟盘 → 复盘 → 导出 | 同样免费（登录后仍跑本机引擎） |
| 策略与数据 | 本机文件数据库 `.quant-desk` | 可显式转存云端，也可只留本机 |
| 云端算力 / 云端运行 | 不可用（本机回测同等可跑） | 可用：策略转存云端后可起云端托管实例 |
| 关机托管 / 手机远程 | 不可用 | 可用 |
| 断网 | 完全可用 | 登录与云端能力不可用，本机仍可用 |
| 数据上传 | 不上传 | 不自动上传，转存需二次确认 |

运行中可随时在「设置 → 当前模式」切换；从在线切回单机时会清理 token 与账号归属，但不会删除任何本地数据。

## 实盘与风控的边界

实盘和强平是这套东西里风险最高的部分，所以设计上是收紧而不是放松：

- **通道白名单**：桌面端只暴露 `KKTrade`（兼容码 `fqgate`）一个实盘通道；`qmt` / `paper` 在协议表里已定义但桌面端不可选（`desktop_supported=False`），不在白名单的一律不放行。
- **fail-closed**：通道未就绪、策略不存在、重复运行时，引擎侧直接拒绝启动，不会退化成"假装成交"。
- **二次确认 + 审计**：一键全停 / 全平 / 全部撤单都要二次确认，操作留审计记录。
- **模拟门槛**：模拟盘满 20 个交易日且回测胜率达标，才允许转实盘，两个条件写在页面上。

两条通道的前置条件、就绪自检与阻断原因逐个怎么修，写在 [docs/channels.md](docs/channels.md)；界面上每条阻断原因都对应一个可执行动作，而不是让人自己去猜配置项。

这些能力随客户端提供，**不存在付费解锁、订阅门槛或兑换码**。客户端全功能可用；云端能力只在客观条件上受限（在线模式、策略已转存），不靠付费或激活码卡人。

> 实盘有真实资金风险，请先在模拟盘验证。本项目不构成任何投资建议。

## 技术栈

| 层 | 选型 |
| --- | --- |
| 容器 | Tauri 2（Rust） |
| 前端 | Vue 3 + TypeScript + Pinia + Vue Router |
| 构建 | Vite 5 |
| UI | Element Plus + 设计令牌（亮 / 暗 / 黑金 ink 三主题，可跟随系统） |
| 图表 | ECharts / vue-echarts |
| 本机引擎 | Python + backtrader（随安装包分发），行情接 kkdate、交易接 kktrade |
| 测试 | Vitest + @vue/test-utils |
| 本地智能体 | `packages/agent-core`（源码引入，无构建步骤） |

原生能力：系统托盘、全局快捷键（Alt+1~8）、每日启动检查更新 + 一键安装、加密存储（stronghold / keyring）、离线检测、Rust 侧 HTTP（绕开浏览器 CORS）、随包 Python 运行时。

## 从源码运行

> 源码仓库为私有仓库，仅授权开发者可访问；最终用户请直接下载安装包（见[下载与安装](#下载与安装)）。

前置：Node ≥ 22.13、pnpm 12（唯一包管理器，锁文件为 `pnpm-lock.yaml`，勿用 `npm install` 以免生成第二份锁文件）、Rust stable，系统依赖见 [Tauri 2 Prerequisites](https://v2.tauri.app/start/prerequisites/)。

```bash
pnpm install          # 安装依赖
pnpm dev              # 仅前端，http://localhost:5183
pnpm dev:tauri        # 桌面端（含 Rust 编译）
pnpm type-check       # 类型检查
pnpm lint:check       # 代码规范检查
pnpm test:run         # 单元测试
```

复制 [.env.example](.env.example) 为 `.env.local` 后按需修改，不要提交。默认网关 `http://localhost:9999`，可在客户端设置里改。

目录结构：

```
src/
├── views/           # 业务视图（agent 个人端 + quant 各模块 + relay + 系统管理）
├── components/      # 布局组件 + 业务组件（含 agent 对话卡片）
├── composables/     # 组合式函数（原生能力 + 量化流 + 轮询/缓存）
├── stores/          # Pinia（app / user / cache / desktop / trading-mode ...）
├── router/          # 动态路由（权限驱动）
├── directives/      # v-permission 权限指令
├── styles/          # tokens.scss 设计令牌（亮 / 暗 / 黑金 ink 三主题 + 跟随系统）
├── api/             # 接口层（axios + tauri-adapter + 本机 quant-desk）
└── config/          # server.ts（平台感知 fetch）、capabilities.ts（模式能力矩阵）

packages/agent-core/ # 本地智能体内核（@kk/agent-core）
src-tauri/           # Rust 侧：commands / capabilities / runtime / 打包配置
docs/screenshots/    # README 截图
scripts/             # 图标生成、离线运行时准备、同步探针
public/              # 内置帮助文档与静态资源
```

## 构建安装包

```bash
pnpm build:tauri   # Windows: msi / nsis；macOS: dmg / app
```

构建前需要准备一样不入库的内容：

**离线 Python 运行时与 wheels** —— `src-tauri/resources/python/3.11.9`、`src-tauri/resources/wheels`、`resources/wheels-extra/`、`resources/vc-runtime/`（VC++ 运行库，torch/lightgbm/onnxruntime 运行所需），以及 `resources/libsodium-26.dll`。用 [scripts/prepare-offline-runtime.ps1](scripts/prepare-offline-runtime.ps1) 准备，或在私有流水线里同步。安装包默认带上全部功能组的依赖（`quant-desk[backtest,parquet,ai,risk]`），用户装完客户端后不需要联网。

量化引擎源码已随仓库提供（`quant-desk/`），`bundle.resources` 直接引用 `../quant-desk/src`、`../quant-desk/pyproject.toml` 与 `../quant-desk/README.md`，不需要另行放置。

缺少运行时资源时 `tauri build` 会在打包阶段失败；`pnpm dev` / `pnpm dev:tauri` 不受影响（本地引擎缺失时桌面端走远程网关）。

## 闭源与授权范围

本仓库是私有的**客户端 + 本机量化引擎源码仓**（不对外公开，不提供源代码），自新版本起适用 [《KK 量化免费软件许可协议 1.0》](LICENSE)（历史版本为 MIT / PolyForm Noncommercial 1.0.0），包含：

- `src/`：前端全部业务视图、组合式函数、设计令牌（亮 / 暗 / 黑金 ink 三主题 + 跟随系统）
- `packages/agent-core/`：本地智能体内核（12 个只打本机的工具）
- `src-tauri/`：Rust 侧命令、托盘、快捷键、自动更新与打包配置
- `quant-desk/`：本机 Python 量化引擎源码（回测、风控、MCP 服务端、Octop 技能）

不随安装包对外提供、也不受本协议约束的内容：

- 云端服务端（网关、行情/交易代理、调度与计费）
- 打包用的 Python 运行时与 wheels（第三方二进制，按各自许可证分发）
- 签名私钥、证书、CI Secret、部署凭据与真实账户信息

对外发布只提供**可执行安装包**（公开仓 `kkquant-releases`）：安装包免费使用（含个人与企业内部使用），无需授权码；禁止获取或反推源代码、反向工程、反编译、二次分发、转售与托管运营。在线模式的云端入口（转存、云端运行）不额外收费、不设兑换码，不影响本地功能的完整可用；云端服务端不对外提供，在线模式需自备网关服务。

## 签名与发布

签名密钥与证书准备见 [src-tauri/SIGNING.md](src-tauri/SIGNING.md)。要点：

- updater 公钥已写入 `src-tauri/tauri.conf.json` 的 `plugins.updater.pubkey`，私钥不入库
- Windows 代码签名、macOS Developer ID 与公证凭据均通过环境变量注入，不提交
- 发布流程：构建 → 产物上传到公开下载仓 [kkquant-releases Releases](https://gitee.com/qink3636/kkquant-releases/releases) → 更新 `desktop-latest.json`

| 变量 | 用途 |
| --- | --- |
| `TAURI_SIGNING_PRIVATE_KEY` / `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | updater 签名 |
| `WINDOWS_CERTIFICATE` / `WINDOWS_CERTIFICATE_PASSWORD` | Windows 代码签名 |
| `APPLE_CERTIFICATE` / `APPLE_CERTIFICATE_PASSWORD` / `APPLE_ID` / `APPLE_ID_PASSWORD` / `APPLE_TEAM_ID` | macOS 公证 |

## 路线图

- [ ] macOS 签名包与公证
- [x] 只读 Web 演示（免安装查看样例回测与风控页面，`/demo` 不接真实数据、不可下单）
- [ ] 更多本机通道适配
- [ ] 策略模板市场（本地导入 / 导出）

## 贡献

- 参与方式与开发约定见 [CONTRIBUTING.md](CONTRIBUTING.md)
- 行为准则见 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 安全问题请按 [SECURITY.md](SECURITY.md) 私下联系，不要开公开 Issue
- 版本变更见 [CHANGELOG.md](CHANGELOG.md)

没想好从哪下手？这里有一份[可认领任务清单](docs/tasks.md)：5 条新人任务（文档补全、模板对齐、样式细节，都不需要跑引擎）加 5 条进阶任务，每条都写了背景、约束和验收标准，提 PR 时在描述里标一句 `Task: T1` 即可。

## 相关文章

- 知乎：为什么我把量化终端做成了「默认不联网」的桌面软件 —— 五个取舍的完整复盘 → <https://zhuanlan.zhihu.com/p/2107459074396903033>
- 掘金：我用 Tauri 2 + backtrader 做了个「断网也能跑」的量化终端 —— 从打包到风控的实现细节 → <https://juejin.cn/post/7710178154623418422>

两篇讲的都是同一套代码：一篇偏产品与取舍，一篇偏技术实现。

## 常见问题

**单机模式需要联网吗？** 日常使用不需要。策略、回测、模拟盘、台账都在本机，断网完全可用；只有启动时的版本检查会请求一次固定清单，失败就静默跳过，不影响进入客户端。

**不开源源码会不会影响使用？** 不影响。安装包可免费下载使用（含个人与企业内部使用），无需授权码，全部本地功能完整可用；只影响在线模式的云端能力（需自备云端服务端），详见[闭源与授权范围](#闭源与授权范围)。

**策略会上传到云端吗？** 不会自动上传。在线模式下也需要显式点「转存到云端」并二次确认。

**支持哪些行情与交易通道？** 2.0.1 起行情统一走 kkdate、实盘统一走 kktrade；guling 已停用，其余通道欢迎提 Issue 讨论。

**数据存在哪？升级会清空吗？** 单机模式在本机 `.quant-desk` 文件数据库，位于用户目录、不在安装目录内。安装包只替换程序文件，不会清理该目录；Rust 侧在下载前还会校验数据目录位置，若被 `QD_DATA_DIR` 指到安装目录内会拒绝更新。在线模式可选转存云端，也可只留本机。

## 免责声明

本项目是交易工具，不提供投资建议，不承诺任何收益。历史回测结果不代表未来表现，实盘交易存在资金损失风险，使用前请充分测试并自行承担风险。

## 许可证

[《KK 量化免费软件许可协议 1.0》](LICENSE)（KK Quant Freeware License 1.0），Copyright (c) 2026 KKQuant。

闭源免费软件：安装包免费使用（含个人与企业内部使用），无需授权码；不提供源代码，禁止反向工程、反编译、二次分发、转售与托管运营。
历史版本：v2.0.1 及更早版本为 MIT；其后的版本为 PolyForm Noncommercial 1.0.0，已合法取得该等版本副本的使用者保留其原有许可权利。
联系方式：qink3636@163.com。完整条款以 [LICENSE](LICENSE) 为准。

如果这个项目对你有帮助，欢迎在公开下载仓 [kkquant-releases](https://gitee.com/qink3636/kkquant-releases) 点 Star 支持一下。

## 支持

赞赏完全自愿，不涉及任何功能解锁：

| 微信支付 | 支付宝 |
|:--:|:--:|
| ![微信](docs/donate/wechat.png) | ![支付宝](docs/donate/alipay.png) |

## 仓库结构（开发者）

本仓库是客户端**私有源码仓库**（Gitee，不对外公开；GitHub 同步镜像同为私有仓库），不提供对外源码访问。公开可见的只有发布仓 [kkquant-releases](https://gitee.com/qink3636/kkquant-releases)：只存放安装包、内核包与更新清单（`desktop-latest.json`），不含任何源代码。

- 根目录：Tauri 2 + Vue 3 前端（`src/`、`public/`）
- `src-tauri/`：Rust 侧（窗口 / 托盘 / 拉起本机引擎）；`src-tauri/resources/` 放打包运行时（python 与 wheels，体积大，已在 `.gitignore` 忽略，用 `scripts/prepare-offline-runtime.ps1` 重新下载）
- `quant-desk/`：本机 Python 引擎源码（作为资源打进安装包，映射见 `src-tauri/tauri.conf.json` 的 `bundle.resources`）
- `packages/agent-core/`：本地包，`@kk/agent-core` 别名直接指向源码

构建：`pnpm install` → `pnpm build` → `pnpm build:tauri`（Windows 需 Rust 工具链与 NSIS）。



