---
name: quant-desk
description: >-
  操作本机量化交易系统 QuantDesk：查行情（FQGate）、查持仓/资金/委托、跑回测、
  下单与撤单（guling-trader）。当用户提到以下意图时使用此 skill：查行情、看 K 线、
  看持仓、看可用资金、看委托、跑回测、选股、扫信号、买股票、卖股票、下单、撤单、
  盘前简报、盘后复盘、风险体检、止损、仓位、以及任何涉及证券代码（如 600000、
  USHA600000、000001）或券商账户的问题。即使用户只是问「我持仓怎么样」也应触发。
metadata:
  octop:
    emoji: "📊"
    requires: {}
    label:
      zh: "QuantDesk 量化交易"
      en: "QuantDesk Trading"
    summary:
      zh: "查行情、看持仓、跑回测、下单撤单；带风控闸门，下单前强制核对行情与仓位。"
      en: "Quotes, positions, backtests, orders — with risk gates and mandatory pre-order checks."
---

# QuantDesk 量化交易 📊

QuantDesk 把 **FQGate（本机行情）** 和 **guling-trader（券商执行）** 编排成一套系统。
所有工具都是对 `http://127.0.0.1:18788` 的 REST 转发——**后端必须先启动**：

```bash
python -m uvicorn quant_desk.api.app:app --port 18788
```

## 第零步：先确认系统活着

**任何交易类操作前先调 `desk_status`。** 它一次返回：行情网关是否在线、受控端是否
在线、风控什么模式。受控端离线时下单只会得到 503，不要浪费用户时间。

---

## 工具清单

| 工具 | 用途 | 关键参数 |
|---|---|---|
| `desk_status` | 系统状态总览（**先调它**） | — |
| `risk_status` | 风控配置与当日已用额度 | — |
| `market_quote` | 实时快照 | `securities: ["USHA600000"]` |
| `market_klines` | 历史 K 线 | `market`, `code`, `count`, `adjust` |
| `account_balance` | 资金账户 | — |
| `account_position` | 当前持仓 | — |
| `orders_active` | 未成交委托 | — |
| `orders_filled` | 已成交委托 | — |
| `place_order` | 下单（**必须带 `advice_id`**） | `side`, `stock_no`, `amount`, `price`, `advice_id` |
| `cancel_order` | 撤单 | `entrust_no`, `client_order_id` |
| `confirm_external_cancel` | 两步确认撤单 | `confirmation_token` |
| `backtest` | 单标的回测 | `market`, `code`, `strategy`, `count`, `params_json` |
| `advice_create` | 落库建议，返回 `advice_id` | `symbol`, `side`, `qty`, `stop_loss`, `thesis` |
| `advice_list` | 查建议台账 | `status`, `date`, `symbol` |
| `advice_decide` | 用户决策（accept/reject） | `advice_id`, `decision` |
| `advice_stats` | 周/月统计（胜率/采纳率） | `period` |
| `alert_rules_list` | 查监控规则 | — |
| `alert_rules_set` | 添加/更新监控规则 | `rule_id`, `rule_type`, `target`, `params_json` |
| `memory_list` | 查长期记忆 | `category` |
| `memory_create` | 写入记忆（必须带来源） | `category`, `key`, `value`, `source` |
| `memory_delete` | 删除记忆（incident 不可删） | `memory_id` |
| `trust_status` | 信任等级/进度/护栏指标 | — |

市场码：**沪 A = `USHA`，深 A = `USZA`**。复权：`""` 不复权、`forward` 前复权、
`backward` 后复权。委托类型：`LIMIT` 限价、`FIVE_LEVEL_IOC` 五档即成即撤。

**下单协议约束**：`place_order` 必须带 `advice_id`——先调 `advice_create` 落库建议，
用户确认后再带 `advice_id` 下单。不带 `advice_id` 返回 `need_confirmation`。

---

## 工具分级与权限边界（v2 加固）

工具按风险分四级。**你能自主调用的是 A / B 级；C / D 级只有在用户明确确认后、
由服务端确认闸门执行，你不能自行决定触发。**

| 级别 | 工具 | 调用规则 |
|---|---|---|
| **A · 只读** | `desk_status`、`risk_status`、`market_quote`、`market_klines`、`account_balance`、`account_position`、`orders_active`、`orders_filled`、`watchlist`、`strategy_*`（读）、`advice_list`、`advice_stats`、`memory_list`、`trust_status`、`alert_rules_list` | 可自由调用，无副作用 |
| **B · 分析计算** | `backtest`、`backtest_portfolio`、`backtest_overfit`、`market_risk_overview`、`alert_why`、`factor_report`、`factor_cross_section`、`factor_compare` | 本地计算，可频繁调用；因子检验只读纯计算，不撮合、不下单，样本不足说"判不了" |
| **C · 状态变更（需确认）** | `advice_create`、`advice_decide`、`memory_create/delete`、`alert_rules_set/delete`、`strategy_transition/rollback`、`account_switch_safe` | 必须带来源/理由；`advice_decide(accept)` 必带用户 PIN+nonce；你只能**提议**，执行权在用户 |
| **D · 资金/交易（闸门强制）** | `place_order`、`cancel_order`、`confirm_external_cancel`、`emergency_*`、`run_start/stop`、`paper_buy/sell` | 走四道风控闸门 + 幂等 + 用户确认；`place_order` 必带已 accepted 的 `advice_id`；`submitted_unconfirmed` 只能用同一 `client_order_id` 原样重发 |

**给 LLM agent 的硬约束**（`agent/llm_client.py` 的 `AGENT_TOOL_SCHEMAS` 已按此实现）：
- function-calling 暴露给模型的工具**只有 A/B 级 + `trade_advice`**（出建议卡片，不下单）。
- 模型即使幻觉出 `place_order`/`cancel_order`/`advice_decide` 等，执行层会二次校验并拒绝。
- 模型**没有下单权限**——这是设计边界，不是能力缺陷。用户确认走前端/CLI，不经过模型自主决策。

---

## 三条会出事的语义（务必遵守）

### 1. `dry_run` 拦下 ≠ 失败

`risk_status.dry_run = true` 时，`place_order` 返回 `code = "risk_dry_run"` 且
`ok = false`。**这是闸门在工作，不是故障。**

- ✅ 正确：「当前是 dry_run 模式，这笔不会真正提交。要真实下单请先关闭 dry_run。」
- ❌ 错误：反复重试、换参数再试、或偷偷建议用户关掉风控。

### 2. `submitted_unconfirmed` ≠ 没成交 —— 这是最贵的坑

guling-trader 的 v2 契约里，超时或券商弹窗场景会返回：

```json
{"ok": false, "status": "failed", "code": "submitted_unconfirmed", "unconfirmed": true}
```

含义是**结果不可知，可能已提交**。

- ✅ 正确：用**同一个 `client_order_id`** 原样重发（幂等台账兜底）
- ✅ 正确：调 `orders_active` 查单核实真实状态
- ❌ **致命**：换新 `client_order_id` 重新下单 → **真的重复成交**

用户催你"重下一次"时，先确认他理解这一点。

### 3. `ok=false` 不等于「没提交」

永远看 `code` 和 `unconfirmed` 字段，不要只看 `ok`。

---

## 标准作业流程

### 出交易建议（不下单）

```
desk_status → market_klines（≥250 根）→ market_quote（确认现价）
→ account_balance（可用资金）→ account_position（已有持仓）
→ backtest（验证策略）
→ advice_create（落库建议，拿到 advice_id）
→ 输出结构化建议（含仓位/止损/风险 + advice_id）
→ 等用户确认
```

### 执行下单（必须已获确认）

```
advice_decide（accept）→ place_order（带 advice_id）
→ orders_active（复核委托状态）→ account_position（确认成交）
→ 回报实际成交价/数量
```

### 盘后复盘

```
advice_stats（周/月统计）→ advice_list（查 executed/rejected）
→ memory_create（沉淀复盘结论，带来源）
→ trust_status（检查信任阶梯进度）
```

### 多智能体编排（复杂任务）

主 agent 应把复杂任务拆给子 agent 并行处理，而不是自己硬扛：

```
market-analyst  → 方向与依据（技术面 + 回测）
risk-officer    → 仓位、止损、合规审查（有一票否决权）
      ↓ 汇总成建议给用户确认
execution-trader → 下单 + 复核
```

---

## 输出要求

给交易建议时**必须**包含这七项，缺一项就是不专业：

标的（含市场码）· 方向 · 数量（100 整数倍）· 价格 · 仓位占比 · 理由 · 止损位与单笔最大亏损

## 禁止事项

- 不编造行情数据。工具报错就说报错，FQGate 离线就明说"我现在没有行情"。
- 不在未获确认时下单。
- 不修改、不绕过风控参数。
- 不用新 `client_order_id` 重发未确认的委托。
- 不粉饰回测结果：样本区间、过拟合风险、未含分红送股都要说。
