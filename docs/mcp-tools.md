# QuantDesk MCP 工具清单（stdio）

这份文档回答四个问题：MCP 暴露了哪些工具、每个工具做什么、怎么把本机 MCP Server 接到 AI 客户端、哪些工具有副作用需要谨慎。

> 单一事实源：`quant-desk/src/quant_desk/mcp_server.py`（所有 `@mcp.tool()`）。
> 本文的 68 个工具、参数与分组由 `docs/scripts/export_mcp_tools.py` 从源码 AST 导出核对（`python docs/scripts/export_mcp_tools.py`）。
> 源码变更后重跑脚本；**本文与源码不一致时以源码为准**。

## 0. 定位与边界

MCP Server 是 **stdio 转发层**，不直连 FQGate / guling-trader：它用 `httpx` 调本机 QuantDesk API（`QD_API_BASE`，默认 `http://127.0.0.1:18788`，端口来自 `config.py` 的单一事实源 `QD_API_PORT`）。MCP、Web 工作台、CLI 三条入口共用同一套风控闸门与会话状态——不存在「AI 绕过风控下单」的旁路（`mcp_server.py` 文件头明确写明）。

请先区分两套工具，不要混为一谈：

| 概念 | 数量 | 单一事实源 | 说明 |
| --- | --- | --- | --- |
| **MCP 工具**（本文） | **68** | `mcp_server.py` 的 `@mcp.tool()` | 经 stdio 暴露给 Octop / 其他 MCP 客户端，含下单、撤单、紧急处置等写操作 |
| **agent 内部工具** | 17 | `agent/llm_client.py` 的 `AGENT_TOOL_SCHEMAS` / `AGENT_TOOL_NAMES` | 给模型 function-calling 的白名单：`desk_status`、`market_quote`、`market_klines`、`account_balance`、`account_position`、`orders_active`、`orders_filled`、`watchlist`、`backtest`、`draft_strategy`、`explain_backtest_diff`、`ledger_summary`、`factor_report`、`factor_cross_section`、`factor_compare`、`risk_status`、`trade_advice`。高风险工具刻意不暴露，模型只出建议卡片 |
| `quant-desk/README.md` 第 4 节的工具列表 | 28 | README（旧清单） | 只列到 `trust_status`，**已落后于源码**；新增的策略广场、多账户、资金分配、紧急处置等工具未列入。以源码 / 本文为准 |

工具性质图例：**只读**＝查询或纯计算，不落库、不改会话、不发单；**会话**＝改变行情网关登录态；**写**＝落库、改配置、发单或改变运行态。统计：**只读 44 / 会话 5 / 写 19**。

## 1. 全量工具（共 68）

### 1.1 系统（2）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `desk_status` | — | 查看 QuantDesk 整体状态：行情网关是否在线、受控端是否在线、风控配置 | 只读 | `GET /api/health` |
| `risk_status` | — | 查看当前风控闸门配置与当日已用额度（dry_run 开启时所有下单只审计不提交） | 只读 | `GET /api/risk` |

### 1.2 行情（11）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `market_quote` | `securities: list[str]`, `market_group: str = 'cn'` | 查询实时行情快照 | 只读 | `POST /api/market/quote` |
| `market_klines` | `market: str`, `code: str`, `count: int = 120`, `interval: str = 'day'`, `adjust: str = 'forward'` | 查询历史 K 线 | 只读 | `POST /api/market/klines` |
| `market_trading_status` | `market: str`, `code: str` | 查询证券交易状态（停牌/交易中/集合竞价等） | 只读 | `POST /api/market/trading-status` |
| `market_depth` | `securities: list[str]` | 查询五档盘口 | 只读 | `POST /api/market/depth` |
| `market_tick` | `market: str`, `code: str` | 查询普通成交明细 | 只读 | `POST /api/market/tick` |
| `market_corporate_action` | `market: str`, `code: str` | 查询除权除息数据 | 只读 | `POST /api/market/corporate-action` |
| `market_intraday` | `market: str`, `code: str` | 查询当日分时数据 | 只读 | `POST /api/market/intraday` |
| `market_trading_days` | `start_date: str`, `end_date: str` | 查询交易日历，日期格式 `YYYYMMDD` | 只读 | `POST /api/market/trading-days` |
| `market_search_symbols` | `pattern: str`, `need_market: str = ''` | 搜索证券；`need_market` 省略时不限定市场 | 只读 | `POST /api/market/search-symbols` |
| `market_complete_code` | `code: str = ''`, `codes: list[str] \| None = None` | 证券代码补全；传 `code` 补单个，传 `codes` 批量 | 只读 | `POST /api/market/complete-code` |
| `market_stock_cn` | `limit: int = 50`, `offset: int = 0` | 沪深证券目录 | 只读 | `POST /api/market/stock-cn` |

注：这些行情查询虽走 `POST`（请求体带参数），但只读取数据，性质为**只读**。`market` 口径为沪 `USHA` / 深 `USZA`。

### 1.3 行情会话（5）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `market_login` | `username: str`, `password: str` | 账号密码登录行情网关 | 会话 | `POST /api/market/login` |
| `market_cached_login` | `client_path: str` | 本机快捷登录，`client_path` 为同花顺安装目录绝对路径 | 会话 | `POST /api/market/cached-login` |
| `market_qr_begin` | — | App 扫码登录：获取二维码，返回 `flow_id` 与二维码 base64 | 会话 | `POST /api/market/qr/begin` |
| `market_qr_poll` | `flow_id: int` | App 扫码登录：轮询扫码状态，`flow_id` 由 `market_qr_begin` 返回 | 会话 | `POST /api/market/qr/poll` |
| `market_logout` | — | 退出行情登录 | 会话 | `DELETE /api/market/session` |

### 1.4 账户与委托（10）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `account_balance` | — | 查询资金账户（可用金额、总资产等） | 只读 | `GET /api/trader/balance` |
| `account_position` | — | 查询当前持仓 | 只读 | `GET /api/trader/position` |
| `orders_active` | — | 查询未成交委托（在飞委托） | 只读 | `GET /api/trader/orders-active` |
| `orders_filled` | — | 查询已成交委托（今日成交） | 只读 | `GET /api/trader/orders-filled` |
| `settlement` | `date_range: str = ''` | 查询结算单，格式如 `'2026-01-01,2026-01-31'`，留空查今日 | 只读 | `GET /api/trader/settlement` |
| `watchlist` | — | 查询自选股列表 | 只读 | `GET /api/trader/watchlist` |
| `accounts` | — | 查询受控端可用资金账号列表（多账户场景） | 只读 | `GET /api/trader/accounts` |
| `query_order` | `client_order_id: str \| None = None`, `entrust_no: str \| None = None`, `device_id: str \| None = None` | 按委托 id 或合同编号查单，至少给一个，优先 `client_order_id` | 只读 | `POST /api/trader/query-order` |
| `switch_account` | `slot: int`, `device_id: str \| None = None` | 切换当前操作的资金账号，`slot` 从 1 开始 | 写 | `POST /api/trader/switch-account` |
| `trader_tools` | — | 查询受控端支持的工具/方法清单（tools/list），用于排查能力差异 | 只读 | `GET /api/trader/tools` |

`query_order` 用于 `submitted_unconfirmed` 场景：核实委托真实状态后再决定重发还是撤单。**重发必须复用原 `client_order_id`**，换新 id 等于真的重复下单。

### 1.5 交易（3，强制过风控闸门）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `place_order` | `side: str`, `stock_no: str`, `amount: int`, `price: float \| None = None`, `order_type: str = 'LIMIT'`, `client_order_id: str \| None = None`, `device_id: str \| None = None`, `advice_id: str \| None = None` | 买入/卖出，经白名单、数量、金额、日内额度、dry_run 闸门 | 写 | `POST /api/order` |
| `cancel_order` | `entrust_no: str`, `client_order_id: str \| None = None`, `device_id: str \| None = None` | 按合同编号（委托号）撤单 | 写 | `POST /api/order/cancel` |
| `confirm_external_cancel` | `confirmation_token: str`, `entrust_no: str \| None = None`, `client_order_id: str \| None = None`, `device_id: str \| None = None` | 两步确认撤单：`cancel_order` 返回 `need_confirm` 后带 token 再调 | 写 | `POST /api/order/confirm-external-cancel` |

`place_order` 的 `advice_id` **必填**：不带时直接返回 `need_confirmation`，不会下单。流程是 `advice_create` 落库 → 用户确认 → `advice_decide(accept)` → 带 `advice_id` 下单。`side` 只能是 `buy` / `sell`；A 股 `amount` 必须是 100 的整数倍。返回 `submitted_unconfirmed` 表示结果不可知、可能已提交，**只能用同一 `client_order_id` 原样重发或先查单，绝不换新 id 重下**。

### 1.6 回测（1）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `backtest` | `market: str`, `code: str`, `strategy: str = 'sma_cross'`, `count: int = 500`, `cash: float = 1000000.0`, `interval: str = 'day'`, `adjust: str = 'forward'`, `commission: float = 0.0003`, `params_json: str \| None = None` | 单标的回测（backtrader，事件驱动，与实盘语义一致），返回收益、最大回撤、胜率与净值曲线 | 只读（纯计算） | `POST /api/backtest` |

`strategy` 可选 `sma_cross` / `buy_and_hold` / `rsi_reversal` / `kdj_reversal`；`params_json` 非法时工具直接返回错误文本，不发给后端。

### 1.7 建议台账（4）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `advice_create` | `symbol: str`, `side: str`, `qty: int`, `market: str = 'USHA'`, `price_ref: float \| None = None`, `stop_loss: float \| None = None`, `position_pct: float \| None = None`, `thesis: str = ''`, `confidence: str = 'medium'`, `evidence_json: str \| None = None` | 落库一条交易建议，返回 `advice_id`（初始状态 `proposed`） | 写 | `POST /api/advice` |
| `advice_list` | `status: str \| None = None`, `date: str \| None = None`, `symbol: str \| None = None` | 查建议台账，可按 `status`/`date`/`symbol` 过滤 | 只读 | `GET /api/advice` |
| `advice_decide` | `advice_id: str`, `decision: str`, `order_client_id: str \| None = None` | 对建议做用户决策 `accept` / `reject`，只能从 `proposed` 决策 | 写 | `POST /api/advice/{advice_id}/decide` |
| `advice_stats` | `period: str = 'week'` | 建议统计：胜率、采纳率、结算数；`period` 为 `week` / `month` | 只读 | `GET /api/advice/stats` |

`advice_create` 的 `evidence_json` **每个数字都要带来源与时间**，裸数字会被判为「无法核对来路」而不展示。这是信任阶梯与复盘闭环的数据基础。

### 1.8 监控规则（2）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `alert_rules_list` | — | 查看当前所有监控规则 | 只读 | `GET /api/alerts/rules` |
| `alert_rules_set` | `rule_id: str`, `rule_type: str`, `target: str = ''`, `params_json: str \| None = None`, `cooldown_secs: int = 1800`, `daily_limit: int = 3`, `level: str = 'P1'`, `enabled: bool = True` | 添加或更新监控规则 | 写 | `POST /api/alerts/rules` |

`rule_type` 见源码 docstring：`stop_loss_hit` / `price_drop_pct` / `price_breakout` / `position_concentration` / `system_degraded` / `risk_cap_usage`；`level` 为 `P0`（立即打断）/ `P1`（正常推送）/ `P2`（汇总简报）。

### 1.9 记忆（3）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `memory_list` | `category: str \| None = None` | 查看长期记忆；`category` 为 `preference` / `lesson` / `incident` | 只读 | `GET /api/memory` |
| `memory_create` | `category: str`, `key: str`, `value: str`, `source: str`, `source_type: str = 'manual'` | 写入一条长期记忆，**必须带来源** | 写 | `POST /api/memory` |
| `memory_delete` | `memory_id: str` | 删除记忆；`incident` 类不可删除（事故教训永久留痕） | 写 | `DELETE /api/memory/{memory_id}` |

### 1.10 信任阶梯（1）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `trust_status` | — | 查看当前信任等级（L1–L4）、进度、护栏指标与升级阻碍 | 只读 | `GET /api/trust` |

升级不由用户拍脑袋授权，而由 agent 用数据挣来。

### 1.11 策略（7）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `strategy_create` | `name: str`, `code: str`, `explanation: str`, `description: str = ''`, `params_json: str \| None = None`, `tags_json: str \| None = None` | 创建策略；代码经沙箱校验（导入白名单 + 无危险调用 + 无未来函数） | 写 | `POST /api/strategy` |
| `strategy_list` | `status: str \| None = None` | 查看我的策略库；状态 `draft`/`verified`/`simulating`/`live`/`stopped` | 只读 | `GET /api/strategy` |
| `strategy_transition` | `strategy_id: str`, `new_status: str` | 策略状态流转；合法路径 `draft→verified→simulating→live→stopped`（`stopped→draft` 回滚） | 写 | `POST /api/strategy/{strategy_id}/transition` |
| `strategy_templates` | — | 列出内置模板（双均线/RSI反转/布林带突破/MACD金叉）及参数说明 | 只读 | `GET /api/strategy/templates` |
| `strategy_generate` | `name: str`, `mode: str = 'template'`, `template: str \| None = None`, `params_json: str \| None = None`, `code: str \| None = None`, `explanation: str = ''`, `backtest_code: str = '600000'`, `backtest_count: int = 500` | AI 生成策略：模板填充或自由代码，自动沙箱校验 + 回测 + 保存 | 写 | `POST /api/strategy/generate` |
| `strategy_detail` | `strategy_id: str` | 查看策略详情：代码、版本历史、回测记录 | 只读 | `GET /api/strategy/{strategy_id}` |
| `strategy_decay_status` | `strategy_id: str` | 查看策略衰减监控：5 项指标 + 等级 `green`/`yellow`/`orange`/`red`；orange 自动暂停、red 自动停用，不可关闭 | 只读 | `GET /api/strategy/{strategy_id}/decay` |

`strategy_create` 的 `explanation` **必填**——这条策略在赌什么，强制解释；沙箱校验不通过或无解释时拒绝创建。

### 1.12 策略广场（2）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `plaza_list` | `source: str \| None = None`, `tag: str \| None = None` | 浏览共享策略代码，只共享代码不做收益排行 | 只读 | `GET /api/strategy-plaza` |
| `plaza_import` | `plaza_id: str` | 导入广场策略到「我的策略」（复制、与原作者解耦），重新跑沙箱校验后存为 `draft` | 写 | `POST /api/strategy-plaza/{plaza_id}/import` |

### 1.13 多账户管理（2）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `accounts_managed_list` | — | 查看 QuantDesk 侧登记的账户配置（`slot` 对应账号序号） | 只读 | `GET /api/accounts` |
| `account_switch_safe` | `slot: int` | 安全切换账户：在飞委托与待确认建议必须为空，否则 409 | 写 | `POST /api/accounts/{slot}/switch` |

与 `accounts()`（查受控端物理账号）不同，`accounts_managed_list()` 查的是本机登记配置。

### 1.14 资金分配（3）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `allocation_summary` | — | 资金分配总览：总资金、默认分配方法、各策略分配与可用额度 | 只读 | `GET /api/allocation` |
| `allocation_get` | `strategy_id: str` | 查看单个策略的资金分配配置与可用额度 | 只读 | `GET /api/strategy/{strategy_id}/allocation` |
| `allocation_set` | `strategy_id: str`, `method: str = 'equal'`, `fixed_capital: float = 0.0`, `weight: float = 1.0` | 设置策略资金分配 | 写 | `PUT /api/strategy/{strategy_id}/allocation` |

`method` 可选 `equal` / `sharpe` / `risk_parity` / `fixed`。

### 1.15 紧急处置（4）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `emergency_all_stop` | — | 一键全停：停止所有策略产生新信号，不撤已有委托，30 秒冷却 | 写 | `POST /api/emergency/all-stop` |
| `emergency_all_close` | — | 一键全平：对所有持仓发卖出委托，不保证全部成交（涨跌停可能卖不出） | 写 | `POST /api/emergency/all-close` |
| `emergency_cancel_all` | — | 紧急撤单：撤销所有未成交委托 | 写 | `POST /api/emergency/cancel` |
| `emergency_tighten_risk` | — | 风控一键收紧：单笔上限/日内额度降至 0，等效禁止新开仓 | 写 | `POST /api/emergency/tighten` |

### 1.16 因子研究（8，全部只读纯计算）

| 工具 | 参数 | 用途 | 性质 | 后端 |
| --- | --- | --- | --- | --- |
| `factor_list` | — | 列出内置因子清单与参数说明（`momentum`/`reversal`/`volatility`/`volume_ratio` 等） | 只读 | `GET /api/factor/factors` |
| `factor_ic` | `code: str`, `market: str = 'USHA'`, `factor: str = 'momentum'`, `count: int = 500`, `interval: str = 'day'`, `adjust: str = 'forward'`, `horizon: int = 5`, `params_json: str \| None = None` | 单因子 IC / IR 分析（因子值与未来 `horizon` 根收益的秩相关） | 只读（纯计算） | `POST /api/factor/ic` |
| `factor_layered` | `code: str`, `market: str = 'USHA'`, `factor: str = 'momentum'`, `count: int = 500`, `interval: str = 'day'`, `adjust: str = 'forward'`, `horizon: int = 5`, `layers: int = 5`, `params_json: str \| None = None` | 单因子分层回测：按因子值分 `layers` 组看各组未来收益是否单调 | 只读（纯计算） | `POST /api/factor/layered` |
| `factor_oos` | `code: str`, `market: str = 'USHA'`, `factor: str = 'momentum'`, `count: int = 500`, `interval: str = 'day'`, `adjust: str = 'forward'`, `horizon: int = 5`, `oos_window: int = 40`, `oos_step: int = 20`, `params_json: str \| None = None` | 单因子滚动样本外检验（滚动窗口内算 IC，看因子是否稳定） | 只读（纯计算） | `POST /api/factor/oos` |
| `factor_report` | `code: str`, `market: str = 'USHA'`, `factor: str = 'momentum'`, `count: int = 500`, `interval: str = 'day'`, `adjust: str = 'forward'`, `horizon: int = 5`, `layers: int = 5`, `oos_window: int = 40`, `oos_step: int = 20`, `params_json: str \| None = None` | 单因子一页式报告：IC + 分层 + 滚动 OOS 合并，任一项失败只在自己那项带 `error` | 只读（纯计算） | `POST /api/factor/report` |
| `factor_compare` | `code: str`, `market: str = 'USHA'`, `factors: list[str] \| None = None`, `count: int = 500`, `interval: str = 'day'`, `adjust: str = 'forward'`, `horizon: int = 5`, `layers: int = 5`, `oos_window: int = 40`, `oos_step: int = 20`, `params_json: str \| None = None` | 同一标的多因子横评：IC、滚动 IC/IR、分层单调与分位收益差；`factors` 留空=全部内置因子，按输入顺序返回、不排序不标最优；单个因子算不出只在该行带 `errors` | 只读（纯计算） | `POST /api/factor/compare` |
| `factor_cross_section_ic` | `codes: list[str]`, `market: str = 'USHA'`, `factor: str = 'momentum'`, `count: int = 500`, `interval: str = 'day'`, `adjust: str = 'forward'`, `horizon: int = 5`, `params_json: str \| None = None` | 多标的横截面 IC：每期按因子值排序算与未来收益的截面秩相关 | 只读（纯计算） | `POST /api/factor/cross-section/ic` |
| `factor_cross_section_report` | `codes: list[str]`, `market: str = 'USHA'`, `factor: str = 'momentum'`, `count: int = 500`, `interval: str = 'day'`, `adjust: str = 'forward'`, `horizon: int = 5`, `layers: int = 5`, `params_json: str \| None = None` | 多标的横截面一页式报告：横截面 IC + 分层，各自独立带 `error` | 只读（纯计算） | `POST /api/factor/cross-section/report` |

因子工具与回测同为 `POST` 传参的**只读纯计算**（不落库、不撮合、不改会话）：计算走纯函数 `quant_desk.factor`，MCP 层只是 `_post` 薄封装，同样受本机 API 闸门约束。`factor` 取内置因子名（先调 `factor_list` 看清单），`params_json` 为因子自身参数 JSON（如 `'{"window":20}'`，非法 JSON 本地拦截不发请求）。横截面工具的 `codes` 为必填代码列表（至少 5 只才有横截面意义，空列表本地拦截）；取数失败的标的会列在响应的 `failures` 中，不静默丢弃。因子报告单项失败时 HTTP 仍为 200，对应项带 `error` 字段，不清空整份报告。多因子横评 `factor_compare` 的 `factors` 留空（或 `[]`）表示对比全部内置因子；单个因子未知或算不出只在该行 `status="error"` 且 `errors` 给出原因，行内指标为 `null`，不影响其他因子，也不排序、不标最优。

## 2. 接入 AI 客户端（stdio 配置）

### 2.1 前置条件

**先启动后端**，MCP Server 只是转发层：

```bash
# 在 quant-desk/ 目录（或已 pip install -e . 的环境）
python -m uvicorn quant_desk.api.app:app --port 18788
# 等价 CLI：quant-desk serve [--port 18788]
```

端口来自 `config.py`：`QD_API_PORT` 默认 `18788`；若本机改过端口，下列配置里的 `QD_API_BASE` 同步修改（**以本机引擎实际端口为准**）。

### 2.2 一键注册（推荐）

```bash
python scripts/install_mcp.py          # 注册
python scripts/install_mcp.py --uninstall
```

脚本幂等写入 `~/.mcporter/mcporter.json`（Octop 的 `mcporter` 技能自动发现），并在配置已存在时合并写入 Claude Desktop（`%APPDATA%/Claude/claude_desktop_config.json`）与 CodeBuddy（`~/.codebuddy/mcp.json`）。注册后用 `mcporter list quant-desk --schema` 核对工具清单。

### 2.3 手写 stdio 配置

配置项与 `scripts/install_mcp.py::_server_entry()` 一致（`<python>` 为**安装了 quant-desk 的 Python 解释器绝对路径**，不要用裸 `python`——本机可能有多个解释器）：

```json
{
  "mcpServers": {
    "quant-desk": {
      "command": "<安装了 quant-desk 的 Python 解释器绝对路径>",
      "args": ["-m", "quant_desk.mcp_server"],
      "env": {
        "QD_API_BASE": "http://127.0.0.1:18788"
      }
    }
  }
}
```

等价启动入口（`pyproject.toml` 的 `[project.scripts]` / `cli.py`）：

| 入口 | 命令 |
| --- | --- |
| 脚本入口 | `quant-desk-mcp`（＝`quant_desk.mcp_server:main`） |
| CLI 子命令 | `quant-desk mcp` |
| 模块直起 | `python -m quant_desk.mcp_server` |

可选环境变量：`QD_API_BASE`（后端地址）、`QD_MCP_TIMEOUT`（默认 35 秒）。详细启动说明见 `quant-desk/README.md`。

## 3. 权限与安全

### 3.1 项目哲学：真钱留本机 / 回环白名单 / 失败显性

- **真钱留本机**：策略、回测、模拟盘、台账都在本机文件库；业务数据不出网。MCP Server 只走 `127.0.0.1`，不直连外部网关。
- **回环白名单**：后端 `QD_API_HOST` 默认 `127.0.0.1`；`config.py` 的 CORS origin 白名单只放本机 dev/桌面端来源；`/api/runtime/endpoints` 对非 `127.0.0.1` / `localhost` / `::1` 地址直接拒绝（400）。**不要把 MCP Server 或后端端口暴露到局域网/公网**。
- **失败显性**：算不出显示「判不了」，读不到报错而不是显示 0；行情不可用就不显示价格；通道未就绪 fail-closed 拒绝启动，不伪装成交。
- **默认 dry_run**：风控四道闸门（标的白名单 / 单笔金额 / 日内累计 / dry_run）。先 `desk_status` 看在线状态、`risk_status` 看闸门，再谈交易。

### 3.2 有副作用的工具（谨慎调用）

| 类别 | 工具 | 风险点 |
| --- | --- | --- |
| 资金交易 | `place_order`、`cancel_order`、`confirm_external_cancel` | 发单/撤单；`place_order` 必须带 `advice_id` 并获用户确认；`submitted_unconfirmed` 时禁止换 id 重下 |
| 紧急处置 | `emergency_all_close`、`emergency_cancel_all`、`emergency_all_stop`、`emergency_tighten_risk` | 批量影响全账户/全策略，其中全平直接发卖出委托 |
| 台账/配置写入 | `advice_create`、`advice_decide`、`alert_rules_set`、`memory_create`、`memory_delete`、`strategy_create`、`strategy_generate`、`strategy_transition`、`plaza_import`、`allocation_set` | 落库或改状态，会影响建议统计、策略运行与资金分配 |
| 会话/账户 | `market_login`、`market_cached_login`、`market_qr_begin`、`market_qr_poll`、`market_logout`、`switch_account`、`account_switch_safe` | 改变登录态或当前账户；因账号密码经参数传入，注意不要在日志/对话里回显凭据 |

只读工具（44 个）可放心编排；写工具（19 个）与会话工具（5 个）建议先向用户展示意图再执行。`account_switch_safe` 已内置「在飞委托为空 + 待确认建议为空」的前置检查。

### 3.3 游客 / 只读边界

- MCP 本身没有独立鉴权体系，安全边界来自**本机进程 + 回环监听**。任何能连到 `127.0.0.1:<port>` 的本地进程都能调用全部 68 个工具，包括下单——不要把端口转发或共享给不可信进程。
- agent 内部工具白名单（17 个，含只读因子检验 `factor_report` / `factor_cross_section` / `factor_compare`）刻意排除 `place_order` / `cancel_order` / `advice_decide` / `memory_delete` 等高风险工具；模型只能产出建议卡片，执行权在服务端闸门 + 用户手里。`agent/llm_client.py` 注释与 `SKILL.md` 的工具分级一致。
- 后端 `/api/trader/call` 只允许 `READONLY_METHODS`；`/api/local/chat` 的游客态只允许 `help`/`diagnose`，禁止 trade/review/scan/briefing/risk_check 且不返回建议卡片；GUEST 数据导入登录态必须显式确认（见 `docs/openapi.md`）。

## 4. 失败显性约定

所有工具都用 `try/except` 包裹后端调用，约定如下（源码见 `mcp_server.py` 的 `_get` / `_post` / `_delete` / `_hint` / `_fmt`）：

1. **HTTP ≥ 400** → 抛 `RuntimeError("HTTP <code>: <resp.text[:300]>")`，被工具捕获后返回中文提示，例如 `查询行情失败：HTTP 503: ...｜请确认 QuantDesk 服务已启动（quant-desk），或设置 QD_API_BASE`。原样暴露后端错误，不吞成空结果。
2. **本地参数校验**先拦：如 `side` 非 `buy`/`sell`、`decision` 非 `accept`/`reject`、`query_order` 两个 id 都没给、`params_json`/`evidence_json` 非法 JSON，直接返回可读错误文本，不发请求。
3. **协议级拒绝**返回结构化 JSON 而非静默失败：`place_order` 无 `advice_id` → `{"ok": false, "status": "failed", "code": "need_confirmation", "message": "..."}`；撤单两步确认返回 `need_confirm`。
4. **结果不可知**显式标注 `submitted_unconfirmed`：禁止换新 `client_order_id` 重下，只能原样重发或先 `query_order` / `orders_active` 核实。
5. **数据缺失不补 0**：行情不可用时报「不可用」，回测样本不足/算不出时说「判不了」；禁止拿 0 顶替缺失数据。
6. **输出格式统一**：`_fmt()` 用 `json.dumps(..., ensure_ascii=False, indent=2, default=str)`，便于 AI 客户端直接阅读与引用。

相关项目哲学见 `README.md`、`docs/features.md`、`docs/channels.md`、`docs/data-capabilities.md`。REST/OpenAPI 侧的错误信封与端点分组见 `docs/openapi.md`。
