# kkquant-contracts · KKQuant 稳定外围契约（MIT）

这是 KKQuant 的**外围契约子包**（历史副本按 **MIT 协议**发布）；主仓库（客户端 + 本机量化引擎）按
[《KK 量化免费软件许可协议 1.0》](../../LICENSE) 授权（闭源免费使用，不对外提供源代码）。两者边界如下：

| 层 | 内容 | 协议 |
|---|---|---|
| **外围契约**（本包） | 数据能力 / Provider / 因子 / 工具审计的**接口形状** | MIT |
| **核心引擎与客户端** | 撮合、风控、状态机、实盘链路、UI | KK Freeware 1.0 |

## 为什么单独分层

量化研究社区需要稳定的**接口约定**来写自己的数据源适配器、因子插件、审计消费方。让这些
契约以 MIT 发布，社区可以在不触碰核心授权的前提下对接；核心的确定性内核与真钱链路仍然
受 NC 保护。这是「开放外围、保护内核」的落地，不改变任何商业化边界。

## 设计要点

1. **结构化契约，不反向依赖**：全部用 `typing.Protocol` + `@runtime_checkable` 定义。
   核心现有类（`Capability` / `Provider` / `FactorSpec` / `ToolCall`）**结构上就满足**这些契约，
   但**不需要 import 本包**——MIT 契约不污染 NC 核心。
2. **核心对齐测试**：`tests/test_core_alignment.py` 从 quant-desk 源码读真实类做 `isinstance`
   校验。它是"契约不是摆设"的证据：契约漂移会立刻被测出来。
3. **失败显性**：契约只规定"怎么表达算不出"（`None` / `error` / 停用标 `enabled=False`），
   不替实现方决定数值。算不出不许拿 0 冒充结论。

## 契约清单

| 模块 | 契约 | 用途 |
|---|---|---|
| `data.py` | `CapabilityContract` / `ProviderContract` | 数据能力词表与数据源适配器；`FACTOR_KEYS` 定义四类可切源通道 |
| `factor.py` | `FactorContract` / `FactorValue` | 因子插件：与 bar 对齐、无前视、算不出为 `None` |
| `audit.py` | `ToolCallContract` / `EvidenceContract` | AI 工具调用审计：每次输出可追到数据来源 |

## 测试

```bash
# 契约自测（零核心依赖）
cd quant-desk
PYTHONPATH=../sdk/kkquant-contracts/src .venv/Scripts/python.exe -m pytest ../sdk/kkquant-contracts/tests/test_contracts.py -q
# 核心对齐（验证 NC 核心满足 MIT 契约）
PYTHONPATH=../sdk/kkquant-contracts/src .venv/Scripts/python.exe -m pytest ../sdk/kkquant-contracts/tests/test_core_alignment.py -q
```

## 授权边界声明（需权利人确认）

本子包采用 MIT 是**代码层面的分层准备**。正式对外发布前，请权利人确认：
- `LICENSE` 中 MIT 文本与"仅适用于本目录"的范围声明；
- 根 `README.md` / `NOTICE` 中的分层说明；
- 是否需要为商业授权单独出具"SDK 不含核心"的法律确认。

未确认前，可按内部约定使用；对外分发以权利人最终决定为准。
