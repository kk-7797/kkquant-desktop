# 更新日志

本文件记录本仓库的重要变更，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 计划中

- 标准版 / 专业版能力边界的显式配置项
- 更多券商通道与行情源的适配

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
