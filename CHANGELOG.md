# 更新日志

本文件记录本仓库的重要变更，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 计划中

- 标准版 / 专业版能力边界的显式配置项
- 更多券商通道与行情源的适配

## [1.0.5] - 2026-11-22

### 新增

- **回测多出三块账**：月度收益热力图（年份 × 12 格、红涨绿跌、空白格表示当月无数据）、年度交易成本占盈利比例（毛盈利 / 交易费用 / 净盈利三系列柱 + 费用占毛利曲线）、费用结构环形图（佣金 / 印花税 / 滑点 / 冲击成本，分项标注"实扣"还是"估算"）。
  - 桌面端放在「回测结果」面板内，三条都摊开但只显示最近 8 年；网页控制台在「回测详情」里新增「成本与收益」tab，排在「可视化分析」之后。
  - 网页控制台的云端任务没有逐笔成交明细，这部分会明确写"费用结构暂不可拆"，只给净利与毛利，不编造分项数字。
- **选在线模式先说明云端未部署**：进入页点「在线模式」先弹说明——云端运行 / 云端回测 / 托管 / 手机远程都要跑在云端服务器上，目前没有足够资金部署，这几项暂时用不了；本机功能与「不设锁、不收费」的口径不变，弹框里直接给出微信 / 支付宝收款码，愿意支持可以打赏，经费到位后云服务上线、届时照旧免费。

### 变更

- **引擎直接算成本口径**：`run_backtest_with_factory` 返回值新增 `monthly_returns` 与 `cost_stats`，用**全量**成交与整条净值曲线计算（不再被 `fills[-100:]` 截断），前端拿到的是权威值。
  - 佣金取真实扣费；印花税按卖出额（2023-08-28 前千分之一、之后万分之五）；滑点按双边万 5 估算；冲击成本固定 0（本引擎不建模）。
  - 每笔成交补 `date` 字段，年拆分靠它落地。

### 修正

- 分年费用率在毛利 ≤ 0 时给 `null`（显示"—"），不再用 0 假装"没有成本"。

## [1.0.4] - 2026-11-21

### 修正

- **修掉"回测点不动、提示 pip install"的根因**：Tauri 在 Windows 上给出的资源目录是 verbatim 路径（`\\?\C:\...`），这条路径被原样传给 `python -m venv`，于是 `pyvenv.cfg` 里的 `home` 也带上了 `\\?\`。CPython 的 getpath 认不出这种前缀，隔离 venv 里的解释器连 `encodings` 都加载不了（`Fatal Python error: init_fs_encoding`），引擎随即回退到没装依赖的随包 python —— 用户看到的就是"回测需要可选依赖"。
  现在所有交给子进程的路径都会先去掉 `\\?\`；已有的坏 venv 会在启动/修复时被识别、删除并重建。（`runtime.rs`：`plain_path` / `ensure_venv`）
- **venv 自愈**：目录存在但 `import fastapi, uvicorn, backtrader, pandas` 跑不通（半截安装、旧版遗留）时，直接删掉重建，不再往坏的 venv 里 pip install；装完再复检一次，缺什么当场报出来。
- **随包 Python 可用性检查**：安装目录真出现过 `Lib\os.py` 丢失的解释器。这种 python 连 `encodings` 都没有，却仍能过"文件存在"检查，以前会报一堆看不懂的 stdin 错误。现在启动即探测，失败直接给"请用最新安装包重装客户端"。
- **一键修复会清掉残留引擎**：端口上蹲着"不是本次启动"的旧引擎时（换过解释器、上一版客户端遗留），以前重建完 venv 又会被复用它。修复流程现在只杀监听该端口的 python 进程（不动其它进程），端口释放后再重建。

### 变更

- **回测失败文案改成能照做的动作**：引擎侧不再抛 `pip install -e ".[backtest]"`，改为"本机回测组件不可用，请在「设置 → 本机引擎」点「一键修复」"；桌面端命中这类错误会弹「一键修复」确认框，装完提示"回来再点一次回测"（不替你偷偷重跑）。
- `/api/health` 增加 `runtime` 段：解释器路径、Python 版本、`backtest_ready`、缺失模块列表。桌面端自检也会多出一行"回测组件：齐 / 缺 xxx"。

### 安全

- **退出登录真正撤销服务端会话**：`api/base.ts` 公开接口白名单收敛为 `/auth/login`、`/auth/captcha`、`/auth/refresh`，退出请求带上 `Authorization`，令牌在后端失效，不再出现"本地清了登录态、服务端令牌还活着"。
- **行情 SSE 遇 401/403 停重连**：`quant-sse.ts` 收到 401/403 立即 `setStatus('error')`、停看门狗并 `expireLogin()`，不再带失效令牌无限重连。
- **策略沙箱收紧**：`sandbox.py` 运行期一律禁止 `import`（仅保留整行 `import backtrader as bt` 的历史兼容写法）；`loader.py` 的 `ast_audit` 要求 `getattr/setattr/delattr/hasattr` 的属性名必须是字符串字面量，堵住 `getattr((), "__cla" + "ss__")` 这类拼接绕过，错误在保存草稿时给出可读提示。
- **本地读文件只读用户选过的路径**：`commands/file.rs::read_file` 改为按对话框登记表（`DialogPathRegistry`）校验后读取，删掉"整个文档目录可读"的旧白名单。
- **风控不再静默跳过**：`risk/control.py::scan` 取不到行情价格时落 `price_unavailable` 事件（同因去重），避免"没检查"被当成"检查通过"。
- **单机模式不写离线态**：`useOffline.ts` 单机分支先清离线态再返回，离线状态只由真实请求结果驱动。

## [1.0.3] - 2026-11-21

### 变更

- **客户端不设能力锁、不收费**：撤掉按订阅 / 套餐 / 兑换码判断的门禁，本机完整流程（含实盘）与云端运行、云端回测、关机托管、手机直控云端策略一律开放；`config/locks.ts` 增 `CLIENT_IS_FREE`，权益判据读它后恒为已开通。
- 灰显只剩客观条件：在线模式的「收费灰显」清单清空（`ONLINE_FREE_LOCKED_CAPABILITIES = []`），单机模式保留「社区 / 市场需要账号身份」「云端运行 / 云端回测需先在线模式并转存策略」，措辞不再提订阅与价格。
- 免责声明文案升到 `v2`：写清客户端不收费、数据只在本机 `.quant-desk`、云端能力的唯一前置是客观条件；老用户会再确认一次。

### 修正

- 在线模式的离线状态改由真实请求结果判定：`navigator.onLine` 在 WebView2 里几乎恒为 true，改在 `api/base.ts` 拦截器里用「拿到网关响应 = 可达、连响应都没有 = 掉线」维护，状态条不再假在线。
- 模式角标、运行目标选择、登录入口、新手引导、回测页、术语表等处的价格 / 订阅表述与对应单测同步收敛（`cloudPricing.spec`、`runTargetSwitch.spec`、`disclaimerGate.spec`、`standaloneLockedEntries.spec`）。

### 已知限制

- 首次启动需初始化本地 Python 依赖（约 10–30 秒），期间显示「引擎启动中」属正常。
- FQGate 插件交易实盘发包需显式打开 `QD_FQGATE_TRADE_ALLOW_LIVE`，程序化入口还需 `QD_CHANNEL_TOKEN`。
- 自动更新未启用签名密钥，升级需手动下载覆盖安装。

## [1.0.2] - 2026-11-21

### 新增

- **Windows 安装包首次上线**：`KK量化_1.0.2_x64-setup.exe`（NSIS）与 `KK量化_1.0.2_x64_zh-CN.msi`，随包分发 Python 运行时，双击即用。
- `docs/channels.md`：两条本机通道的前置条件、就绪自检接口、阻断原因对照表（含 `QD_CHANNEL_TOKEN`、`QD_FQGATE_TRADE_ALLOW_LIVE`、`QD_RISK_DRY_RUN` 的实际影响面）。
- `docs/features.md` 补「7 项并列导航 + 页签聚合」映射表，与 14 个模块小节一一对应。

### 变更

- 左侧导航收敛为 7 项并列（工作台 / 策略 / 交易 / 复盘 / 账户 / 设置 / 打赏作者），策略、交易、账户三类页面收进 hub 页页签，原路径保留并由 `alsoRoutes` 保持高亮。
- 赞赏支持改为独立页面，**不再以兑换码解锁任何功能**，全部能力开箱可用。
- 仓库合并为单一仓库：客户端与 `quant-desk` 本机引擎源码同仓，原 `kkquant-releases` 发布仓已删除，updater endpoint 改指本仓库 Release。
- 仓库语言标记 TypeScript，简介补充 FQGate / guling-trader / backtrader 链路关键词。

### 修正

- README「它接什么」更正 FQGate 的通道角色：它是**一个进程两个角色**（行情源 + 限价单插件交易通道），不是"只做行情"；两种下单出口都过同一道风控闸门与 PreGate。
- README「下载与安装」从占位文件名改为真实文件名与直链，并补充未做代码签名（SmartScreen 提示）与自动更新未启用签名密钥的说明。
- 赞赏二维码重做为 720×720 深色卡片 + 金色描边，替换原截图式图片。

### 已知限制

- 自动更新未启用签名密钥，升级需手动下载覆盖安装。
- macOS 无签名包，公证流程未完成；`qmt` / `paper` 通道协议已定义但桌面端不可选。
- 构建机需自备 `src-tauri/resources/` 下的 Python 运行时与 wheels（不入库）。

## [1.0.0] - 2026-11-20

### 新增

- 首次公开发布桌面客户端源码（Tauri 2 + Vue 3 + TypeScript + Vite）。
- 策略开发、回测、模拟盘、实盘运行、风控与台账的业务视图。
- 原生能力：系统托盘、全局快捷键、自动更新、离线检测、文件导出、剪贴板、Rust 侧 HTTP。
- 登录凭据与敏感配置加密存储（stronghold / keyring）。
- 多端同步与移动端控制相关视图（含 relay 通道配置）。
- 设计令牌体系 `src/styles/tokens.scss`，支持亮/暗双主题。
- 本地 `@kk/agent-core` 前端包（源码引入，无构建步骤）。
- 单元测试：Vitest（前端 + agent-core）。

### 说明

- 安装包与更新清单统一在本仓库 Releases 分发：<https://gitee.com/qink3636/kkquant-desktop/releases>（原独立发布仓已并入）。
- 本仓库不含 Python 运行时、wheels 与签名私钥，打包前需自行准备，详见 [README](README.md) 与 [src-tauri/SIGNING.md](src-tauri/SIGNING.md)。
