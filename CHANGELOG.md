# 更新日志

本文件记录本仓库的重要变更，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 计划中

- 标准版 / 专业版能力边界的显式配置项
- 更多券商通道与行情源的适配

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
