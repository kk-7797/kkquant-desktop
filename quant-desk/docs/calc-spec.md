# 数值层（`quant_desk.calc`）口径说明

编号：KKQ-IMP-CALC-001
适用版本：`quant-desk` 2.0.7+（T1 落地）
状态：已实现，58 例单测覆盖（`quant-desk/tests/calc/`）

本层只做一件事：**把「算一个数」变成「算一个可信、可解释、可拒绝的数」**。
指标本身没有新发明，价值在于口径统一——同一个增长率不会在一个页面显示 18.18%、
在另一个页面显示 0.18，也不会在基期为负时悄悄给出一个巨大的百分比。

---

## 1. 为什么需要这一层

没有这层时，同一个数字在四处各算一遍：前端图表、API 响应、报告文案、智能体回答。
四处各写一遍 `(a-b)/b*100`，迟早出现：

- 单位混用：元 / 万元 / 亿元 相加；
- 比率混用：`0.1818` 和 `18.18` 都叫「增长率」；
- 无意义数字：基期亏损时算同比、样本 3 个点算分位数、缺季数据插值补齐；
- 静默出错：分母为 0 返回 `inf`，前端显示「∞%」。

本层用一条规则收口：**能不能算由函数判定，算出来是什么单位由类型分开，
展示成什么由 `display` 给**。

---

## 2. 结果信封

所有对外函数返回 `CalcResult`：

| 字段 | 含义 |
| --- | --- |
| `status` | `ok` / `not_meaningful` / `error` |
| `value` | 只在 `ok` 时有意义；`not_meaningful` 时为 `None` |
| `unit` | `ratio`（小数）/ `percent` / 元 / 万元 / 亿元 / 股 / 倍 / 天 … |
| `display` | 给人看的字符串，如 `18.18%`、`12.34 亿元`、`—` |
| `reason` | 为什么不算（`base_non_positive`、`insufficient_samples` …） |
| `details` | 计算过程用的输入（便于在界面「为什么」里展开） |

三条硬规则：

1. **`ok` 必过有限性检查**：`ok()` 递归扫描 `value` 中的 `inf` / `NaN`，命中即降级为
   `error`，不允许把非有限值交给展示层。
2. **比率一律存小数**：`growth_rate(100, 118.18)` 返回 `0.1818`（`unit="ratio"`），
   展示层再转百分比。这样「比率」在库里只有一个含义。
3. **拒绝比瞎算好**：算不出来时返回 `not_meaningful` + `reason`，绝不返回 `0`
   或插值结果——`0` 会被下游当成真实观测值。

---

## 3. 单位

- 只认 `元 / 万元 / 亿元`（`MONEY_UNITS`），支持 `to_base` 统一到元再比较。
- 金额入参可以是字符串（带千分位、带「亿」字），`as_number` 负责清洗；
  清洗不出来就是 `error`，不做猜测。
- 百分比输入用 `ratio()` 归一：`"18.18%"` → `0.1818`，`18.18` → `18.18`（按调用方声明的
  `is_percent` 解释），避免「18.18 到底是 18.18 还是 1818%」这种反复踩的坑。

---

## 4. 公式与门槛

| 函数 | 口径 | 拒绝条件 |
| --- | --- | --- |
| `growth_rate(current, base)` | `current/base - 1`，**不设上限** | `base <= 0` → `not_meaningful` |
| `ratio(numerator, denominator)` | 同单位两量相比（毛利率/费用率/占比） | 分母 `<= 0` → `not_meaningful` |
| `forward_cagr(eps_t, eps_t_plus_n, years=2)` | 一致预期 EPS 的复合增速 | EPS 跨零或为负 → `not_meaningful`；`|CAGR| > 500%` → 抛 `CalcError`（视为输入单位错） |
| `percentile_rank(history, current)` | 当前值在历史中的分位（0–100） | 有效样本 `< 20` → `not_meaningful`；默认剔除 `<= 0` |
| `pe_ttm_from_parts(mcap, cap_unit, ttm_profit, profit_unit)` | 总市值 / TTM 归母净利 | 市值或净利 `<= 0`（亏损） |
| `forward_pe(price, eps_forecast)` | 现价 / 一致预期 EPS | 现价或 EPS `<= 0`；单位口径必须同时给或同时不给 |
| `consensus_dispersion(low, mean, high)` | 一致预期离散度（最高/最低） | 任一 `<= 0`；不满足 `low <= mean <= high` 抛 `CalcError` |
| `earnings_surprise(actual, estimate=None, low=, high=)` | 超预期幅度 | 无一致预期时用 `low/high` 中点并在 details 标 `estimate_is_midpoint` |
| `earnings_reaction(klines, events, lookback=4)` | 事件日反应（停牌顺延） | 样本 `< 2` |

`growth_rate` 不设上限、`forward_cagr` 卡 500%，是两个不同的取舍：
前者是**事实**（扭亏为盈的同比就该很大，压掉就是造假），后者是**预测**
（多年复合增速超过 5 倍基本是输入错了，直接报错让人复核）。

---

## 5. 时间序列

| 函数 | 用途 | 缺数据时 |
| --- | --- | --- |
| `quarterize(cumulative, unit)` | 累计口径（一季报/半年报/三季报/年报）拆单季 | 任一期缺失 → `not_meaningful` |
| `latest_quarter(rows)` | 取最近一期单季 | 空 → `not_meaningful` |
| `ttm_sum(quarters)` | 最近四个单季求和 | 不足四季 → `not_meaningful` |
| `ttm_yoy(cur, prev)` | TTM 同比 | 任一侧不完整 → `not_meaningful` |
| `qoq(single_quarters, end_period, unit)` | 单季环比 | 缺期 → `not_meaningful` |
| `ttm_from_ytd(cumulative, end_period, unit)` | 用累计数拼 TTM（季报场景） | 缺季 → `not_meaningful` |
| `ttm_yoy_from_ytd(...)` | 累计口径直接算 TTM 同比 | 缺季 → `not_meaningful` |

**一律不插值**。A 股财报口径下，缺一期就说明「这个 TTM 不存在」，插值出来的
数字看起来连续，实际是把两个不相邻的报告期拼在一起。

---

## 6. 与公共研究源的衔接

`fundamental.report` 抓回来的是**累计口径**、可能只有三季报。正确用法：

```python
from quant_desk.calc import ttm_from_ytd, ttm_yoy_from_ytd

ttm = ttm_from_ytd(rows, end_period="2026Q3", unit="元")   # 缺季 → not_meaningful
yoy = ttm_yoy_from_ytd(rows, end_period="2026Q3", unit="元")
if yoy.status == "ok":
    show(yoy.display)              # 18.18%
else:
    show("—", hint=yoy.reason)     # 缺季，不显示数字
```

`fundamental.report` 不提供资产负债率，`debt_ratio` 不参与上述任何计算；
需要时走文件导入。

---

## 7. 调用约定

- 新增指标：先写 `formulas.py` 里的纯函数并配 `tests/calc/` 用例，再用
  `@calc_function` 转成信封；不要在 API 层或前端各写一份公式。
- 前端只消费 `display` 与 `status`，**不要**自己再格式化 `value`——否则小数/百分比
  的口径又会在两端分叉。
- `CALC_VERSION` 随口径变更递增；口径变了但版本没变，历史结果就无法解释。

---

## 8. 与参考实现的关系

本层的设计取向（信封、拒绝无意义计算、比率存小数、缺数据不插值）参考了
Vibe-Research（MIT，Copyright (c) 2026 simonlin1212）的 `calc/SPEC.md` 思路，
**未复制其代码**；函数签名、状态机与阈值均按本项目的 A 股口径重新实现。
许可声明见仓库根目录 `THIRD_PARTY_LICENSES.md`。
