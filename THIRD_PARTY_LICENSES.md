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

## 参考实现（借鉴设计，未复制代码）

| 项目 | 许可 | 借鉴范围 |
|---|---|---|
| [Vibe-Research](https://github.com/simonlin1212/Vibe-Research) | MIT | 数值层「计算信封 + 拒绝无意义计算」的取向（`quant-desk/src/quant_desk/calc/`）、报价时效判定思路（`data/quote_freshness.py`）、回答数字溯源标注（`src/utils/numberFidelity.ts`）、公共研究数据的字段口径 |

上述借鉴均为**独立重新实现**：函数签名、状态机、阈值与文案按本项目的 A 股口径
重写，未复制其源码。相关口径说明见 `quant-desk/docs/calc-spec.md`、
`docs/data-capabilities.md`。

按 MIT 许可要求保留其版权声明：

```
MIT License

Copyright (c) 2026 simonlin1212

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### 数据来源声明

「公共研究源」功能（默认关闭）在用户显式开启后访问东方财富的公开网页接口，
仅在本机用于个人研究，不转存为对外服务、不再分发。该接口的用户条款与商用
许可尚未逐条审核，因此：**该功能默认关闭，商用前须自行确认来源条款**；
关闭时不产生任何外部请求（`quant-desk/tests/test_zero_egress.py` 守住）。

> 以上为人工整理的关键项，不构成法律意见。发布二进制前应以实际 lock 文件复核，
> 并在安装包内保留本文件与各依赖的许可声明。
