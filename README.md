# k-desktop-unified

> KK 量化交易桌面客户端（统一实现：k-desktop 业务视图 + apps/desktop 原生能力）
>
> Tauri 2.0 + Vue 3 + TypeScript + Vite 5

## 快速开始

```bash
# 安装依赖
pnpm install

# 开发模式（仅前端，http://localhost:5183）
pnpm dev

# 开发模式（Tauri 桌面，含 Rust 编译）
pnpm dev:tauri

# 类型检查
pnpm type-check

# Lint
pnpm lint

# 构建桌面安装包（Windows: msi/nsis, macOS: dmg）
pnpm build:tauri
```

**前置要求**：Node ≥ 22, pnpm ≥ 10, Rust stable, 系统依赖见 [Tauri 2.0 Prerequisites](https://v2.tauri.app/start/prerequisites/)

## 项目定位

面向量化交易员的本地桌面终端，复用 Web 端 `kk-vue` 的业务视图（quant 16 模块 + relay），叠加原生能力：

- 系统托盘（状态指示 + 右键菜单）
- 全局快捷键（Alt+1~8 切换模块）
- 自动更新（启动时静默检查 + 灰度）
- 加密存储（stronghold，登录 token / 敏感配置）
- 离线检测（StatusBar 指示）
- 文件导出 / 剪贴板
- Rust 侧 HTTP（绕过 CORS）

## 与 kk-vue 的关系

本目录**裁剪迁入** kk-vue 的业务视图（非别名引用），按「用策略」而非「开发/运维策略」裁剪：

- ✅ 实盘运行 / 模拟交易 / 报告绩效 / 研究分析 / 风控只读 / 策略只读+启停 / relay PendingCodes
- ❌ dev-studio / engine / ifind / audit / report-approval / research / data-source

## 目录结构

```
src/
├── views/           # 业务视图（Layout + Home + Login + quant/16模块 + relay）
├── composables/     # 10 个组合式函数（原生能力 + 量化流）
├── stores/          # Pinia（app/user/cache/desktop）
├── router/          # 动态路由（权限驱动）
├── directives/      # v-permission 权限指令
├── styles/          # tokens.scss 设计令牌（亮/暗双主题）
├── components/      # 布局组件 + 业务组件
├── api/             # API 接口
└── config/          # server.ts（平台感知 fetch）

src-tauri/
├── src/commands/    # 7 类 Rust 命令
├── capabilities/    # Tauri 2.0 权限（最小权限原则）
├── tauri.conf.json  # Tauri 配置
└── SIGNING.md       # 签名指南
```

## 签名与发布

见 [`src-tauri/SIGNING.md`](src-tauri/SIGNING.md)。CI 在 `.github/workflows/desktop-release.yml`，触发 `desktop-v*` tag。

**需配置的 CI secrets**：
- `TAURI_SIGNING_PRIVATE_KEY` / `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` — updater 签名密钥
- `WINDOWS_CERTIFICATE` / `WINDOWS_CERTIFICATE_PASSWORD` — Windows 代码签名
- `APPLE_CERTIFICATE` / `APPLE_CERTIFICATE_PASSWORD` / `APPLE_ID` / `APPLE_ID_PASSWORD` / `APPLE_TEAM_ID` — macOS 公证
- `DESKTOP_DOWNLOAD_BASE_URL` / `UPDATE_SERVER_TOKEN` / `UPDATE_SERVER_ENDPOINT` — 更新服务

**updater pubkey**：`tauri.conf.json` 中 `plugins.updater.pubkey` 已生成并写入。

## 双产品变体

本目录为**标准版与专业版共同代码基座**（单基座 + 双变体，不物理拆分代码库）。

- **标准版**：业务视图 + 基础桌面能力（窗口/缓存/HTTP/通知/动态路由/权限指令/设计令牌）
- **专业版**：标准版 + 原生增强能力（系统托盘/全局快捷键/自动更新/离线检测/文件导出/剪贴板）

> 详细边界见主仓库 `docs/10-多租户/90-规划与提案/桌面客户端/桌面客户端-双版本功能边界.md`（2026-11-17 补写）。
> 注意：代码中**没有**构建期版本开关；"标准版/专业版"是交付口径，真正的能力边界由 `SessionMode` / `UiMode` / 能力标签三个正交维度决定。

## 命名说明

| 维度 | 值 |
|------|-----|
| 目录名 | `kk-desktop` |
| package.json name | `k-desktop-unified` |
| Cargo.toml package name | `k-desktop-unified` |

目录名与包名不一致为历史遗留：目录最初命名为 `k-desktop-new`（表示"新版重构"），2026-09-26 重命名为 `kk-desktop` 并上移至 `apps/frontend/`；包名采用 `k-desktop-unified`（表示"统一实现"）保持不变。

## 相关文档

设计文档位于主仓库 `docs/10-多租户/90-规划与提案/桌面客户端/`：

- `桌面客户端.md` — 架构与模块
- `桌面客户端-评估与优化方案.md` — 评估与优化
- `桌面客户端-UI设计规范.md` — UI 规范（2026-11-17 补写）
- `桌面客户端-双版本功能边界.md` — 版本/模式边界（2026-11-17 补写）

## 本仓库说明

本仓库是 `kk-desktop` 客户端的独立发布仓库，已内置前端依赖的本地包 `packages/agent-core`（`@kk/agent-core`，源码引入，无构建步骤）。

以下内容不入库，需要自行准备：

- `node_modules/` — `pnpm install` 生成
- `dist/` — `pnpm build` 生成
- `src-tauri/target/` — Rust 构建产物
- `src-tauri/resources/` — 打包用的嵌入式 Python 运行时与 wheels，需从主仓库 `apps/frontend/kk-desktop/src-tauri/resources` 同步后再执行 `pnpm build:tauri`

安装包见本仓库 Releases 页。