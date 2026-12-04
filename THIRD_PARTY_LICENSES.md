# 第三方组件许可

本文件列出本项目直接使用的关键第三方组件及其许可。完整清单以
`pnpm-lock.yaml`、`src-tauri/Cargo.lock`、`quant-desk/pyproject.toml`
以及各依赖包内 LICENSE 为准。

| 组件 | 用途 | 许可 |
|---|---|---|
| Vue 3 | 前端框架 | MIT |
| Vue Router | 路由 | MIT |
| Pinia | 状态管理 | MIT |
| Element Plus | UI 组件库 | MIT |
| ECharts | 图表 | Apache-2.0 |
| axios | HTTP 客户端 | MIT |
| Tauri 2 | 桌面壳 | MIT 或 Apache-2.0（双许可，择一遵守） |

Python 引擎（`quant-desk/`）的依赖见其 `pyproject.toml`；可用 `pip-licenses` 生成完整清单。

> 以上为人工整理的关键项，不构成法律意见。发布二进制前应以实际 lock 文件复核，
> 并在安装包内保留本文件与各依赖的许可声明。
