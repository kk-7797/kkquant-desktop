# relay-lite 本地 sidecar（可选）

> 状态：v1.0 **不实现**，仅占位。桌面端先走远端 relay（配对码绑定到远端 relay:8585）。

## 用途

macOS 无 guling-trader（同花顺仅 Windows）。当 macOS 用户需要本地直连 trader 端时，
可在 Tauri sidecar 内嵌轻量 relay-lite（Rust 实现或拉起本地 Python relay 子进程），
桌面端本身作为 trader 端直连远端 relay:8585，降低对 Windows 客户端的依赖。

## v1.0 决策

先走远端 relay：macOS 用户用配对码绑定到远端 relay 即可（远端 relay 对接 Windows guling-trader）。
本目录保留作为 v1.1+ 增强项的占位。

## 规划（v1.1+）

- `relay-lite`（Rust）：实现 relay 的 WebSocket 握手 + SM2 验签 + Trading API 转发子集
- 或拉起本地 Python relay 子进程（复用 `apps/backend/k-python/relay`）
- 在 `tauri.conf.json` 的 `bundle.externalBin` 注册 sidecar 二进制
- 桌面端通过 `@tauri-apps/api/shell` 拉起 sidecar，健康检查后切换为本地链路

## 相关

- 实施文档：`../../../../../docs/10-多租户/90-规划与提案/桌面客户端/桌面客户端-实施文档.md` §7 MR#D5
- relay 端口：WebSocket `8585` / Trading API `8000` / Admin API `8001`
- SM2 用 hutool `cn.hutool.crypto`（见 `stack-hutool-sm2-crypto`）
