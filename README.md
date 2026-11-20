# KK 量化桌面客户端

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

- **策略开发**：代码 / 可视化编写策略，复用内置因子与指标库，版本与参数集中管理
- **回测与分析**：历史行情复现策略表现，输出收益、回撤与逐笔明细，支持多组参数对比
- **模拟盘 / 实盘**：先在模拟盘验证，再切实盘运行，持仓、委托与运行状态实时可见
- **风控与台账**：限额、强平与异常告警前置拦截，委托成交与资金流水可追溯
- **多端接续**：桌面端承担重任务，Web 与移动端随时查看进度，账号与策略配置一致

### 原生能力（桌面端）

- 系统托盘（状态指示 + 右键菜单）
- 全局快捷键（Alt+1~8 切换模块）
- 自动更新（启动静默检查 + 灰度）
- 加密存储（stronghold / keyring，登录 token 与敏感配置）
- 离线检测、文件导出、剪贴板
- Rust 侧 HTTP（绕过浏览器 CORS）

## 技术栈

| 层 | 选型 |
| --- | --- |
| 容器 | Tauri 2（Rust） |
| 前端框架 | Vue 3 + TypeScript + Pinia + Vue Router |
| 构建 | Vite 5 |
| UI | Element Plus + 设计令牌（亮 / 暗双主题） |
| 图表 | ECharts / vue-echarts |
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
├── views/           # 业务视图（quant 各模块 + relay + 系统管理）
├── components/      # 布局组件 + 业务组件（含 agent 对话卡片）
├── composables/     # 组合式函数（原生能力 + 量化流 + 轮询/缓存）
├── stores/          # Pinia（app / user / cache / desktop / trading-mode ...）
├── router/          # 动态路由（权限驱动）
├── directives/      # v-permission 权限指令
├── styles/          # tokens.scss 设计令牌（亮/暗双主题）
├── api/             # 接口层（axios + tauri-adapter）
└── config/          # server.ts（平台感知 fetch）等

packages/agent-core/ # 本地智能体内核（@kk/agent-core，源码引入）
src-tauri/           # Rust 侧：commands / capabilities / runtime / 打包配置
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

因此「自行构建出可运行客户端」需要自备 QQ/网关服务或按上文补齐资源；仅阅读、二次开发前端与桌面壳不受影响。

## 贡献

- 参与方式与开发约定见 [CONTRIBUTING.md](CONTRIBUTING.md)
- 行为准则见 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 安全问题请按 [SECURITY.md](SECURITY.md) 私下联系，不要开公开 Issue
- 版本变更见 [CHANGELOG.md](CHANGELOG.md)

## 许可证

本项目基于 [MIT](LICENSE) 许可证开源，Copyright (c) 2026 KK 量化。
