# QuantDesk

把 **Octop（AI 大脑）** + **FQGate（行情数据）** + **guling-trader（券商执行）**
编成一台可实际下单的专业量化交易客户端。

```
Layer 5  交互    Octop（独立进程，已装）      Web控制台 / CLI / IM / cron / 多Agent / 长期记忆
                        │ MCP over stdio
Layer 4  编排    quant-desk（本工程）         mcp_server · risk · backtest · api · relay
                    │                    │
Layer 3  数据    FQGate（:17281）        Layer 3  执行   guling-trader（券商 + 幂等台账）
```

三方能力**互不重叠**，缺口由本工程补齐：

| 能力 | Octop | FQGate | guling-trader | quant-desk |
|---|---|---|---|---|
| AI / 多智能体 | ✅ | — | — | 通过 MCP 接入 |
| 行情 / K 线 | — | ✅ | 代理转发 | ✅ 直连 + 兜底 |
| 券商下单 | — | 明确不做 | ✅ | ✅ + 风控闸门 |
| 策略 / 回测 | — | — | ❌ | ✅ backtrader |
| 风控闸门 | — | — | 仅信号护栏 | ✅ 四道闸门 |

---

## 1. 安装

```bash
cd quant-desk

python -m pip install -e .            # 核心：行情 + 交易 + MCP
python -m pip install -e ".[backtest]" # 可选：回测（backtrader + pandas）
python -m pip install -e ".[parquet]"  # 可选：Parquet 数据集（pyarrow）
python -m pip install -e ".[ai]"       # 可选：AI 训练与蒸馏（torch + onnxscript）
python -m pip install -e ".[risk]"     # 可选：风险预警模型推理（lightgbm）
# 桌面客户端随包离线安装的是全部功能组：".[backtest,parquet,ai,risk]"

cd web && npm install                  # 工作台前端
```

> **Python 3.15 注意**：依赖里刻意没用 `uvicorn[standard]`——它会拉入 PyYAML，
> 而 PyYAML 在 3.15 上没有预编译 wheel，会退化为源码构建并要求 MSVC 构建工具。

## 2. 启动

```bash
# 后端（内嵌 relay + 工作台 API，单进程单端口 18788）
python -m uvicorn quant_desk.api.app:app --port 18788

# 前端
cd web && npm run dev        # http://localhost:5173
```

> **端口口径：18788**。桌面端 `src/api/modules/local.ts` 里写死 `LOCAL_AI_PORT = 18788`
> （桌面运行时先试 18788，占用时换随机端口）；guling-trader 的 `config.json`
> 里 `ws_endpoint` 也要指向 `127.0.0.1:18788`。本文件旧版本写成 8788 是笔误。

### 一键启动（Windows，推荐）

在仓库里从源码跑，有两个坑会让人误以为"FQGate/guling 没被识别到"：

1. 包在 `src/` 下，不带 `PYTHONPATH` 会直接 `ModuleNotFoundError: No module named 'quant_desk'`
2. 端口上已有实例时再起一个，第二个实例的 relay 收不到 guling 的连接，界面还是"执行通道未知"

```powershell
pwsh -File apps/python-services/quant-desk/scripts/serve.ps1
# 可选：-Port 18788 -DataDir "$env:TEMP\qd-run" -Python <venv 里的 python.exe>
```

脚本会：选解释器（`%APPDATA%\KK\runtime\venv` 优先）→ 设 `PYTHONPATH`/`QD_DATA_DIR` →
端口已占用就只报状态不起第二个 → 等 `/api/health` 通过 → 打印 `market.online` 与
`trader.sessions` 数量。日志落在 `%TEMP%\qd-<port>.out.log` / `.err.log`。

> 界面上的"引擎未连接 / 行情不可用 / 执行通道未连接"是三个不同层级：quant-desk 没起来时，
> 即使 FQGate(17281) 和 guling-trader 都已启动，前端也读不到任何数据。


## 3. 接入 guling-trader（**不改动其源码**）

guling-trader 是「出向 WS 客户端」，原本只能被云端调用。本工程内嵌了一个
mini-relay，让它连上来即可被本机反向调用。

在 guling-trader 的 `guling-trader-data/config.json` 里加一行：

```json
{ "ws_endpoint": "127.0.0.1:18788" }
```

它的 `_normalize_endpoint` 会自动补全为
`ws://127.0.0.1:18788/api/trader-tunnel`。启动后应看到日志：

```
受控端已自动配对并上线 device=xxxx
```

本机授信场景下 relay 会**自动完成配对**（`pair_init → pair_pending → bind_ok`），
无需人工输入配对码。

## 4. 接入 Octop

```bash
python scripts/install_mcp.py
```

脚本会幂等地把 MCP Server 写进 `~/.mcporter/mcporter.json`（Octop 内置的
`mcporter` 技能会自动发现）以及已安装的其他 AI 客户端配置。之后在 Octop 里
对 Agent 说「查一下浦发银行的行情和我的持仓」即可调用。

暴露的工具：`desk_status` `risk_status` `market_quote` `market_klines`
`account_balance` `account_position` `orders_active` `orders_filled`
`settlement` `watchlist` `accounts` `query_order` `switch_account`
`trader_tools` `place_order` `cancel_order` `confirm_external_cancel` `backtest`
`advice_create` `advice_list` `advice_decide` `advice_stats`
`alert_rules_list` `alert_rules_set` `memory_list` `memory_create` `memory_delete`
`trust_status`

> MCP Server 只是转发层，**必须先启动后端**。它不直连 FQGate / 受控端，
> 而是走 `http://127.0.0.1:18788`，确保 AI、Web 工作台、CLI 三条入口共用
> 同一套风控闸门——不存在「AI 绕过风控下单」的旁路。

## 5. 风控（默认 dry_run）

**默认只审计不下单。** 四道闸门：标的白名单 / 单笔金额 / 日内累计 / dry_run。

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `QD_RISK_DRY_RUN` | `true` | 开启时下单只记录、不提交 |
| `QD_RISK_SYMBOLS` | 空 | 标的白名单，逗号分隔；空=不限 |
| `QD_RISK_MAX_ORDER_VALUE` | `0` | 单笔金额上限（元）；0=不限 |
| `QD_RISK_DAILY_CAP` | `0` | 日内累计上限（元）；0=不限 |
| `QD_RISK_MAX_QTY` | `0` | 单笔数量上限（股）；0=不限 |

其余：`QD_KKDATE_URL`（默认 `http://127.0.0.1:8787`）、`QD_KKTRADE_URL`（默认 `http://127.0.0.1:17800`）、
`QD_KKTRADE_TOKEN[_FILE]`、`QD_API_PORT`、`QD_RPC_TIMEOUT`、`QD_DATA_DIR`。

## 6. 一条必须记住的下单语义

guling-trader 的 contract v2 里，**`status=failed` 不等于「未提交」**。
超时/弹窗场景会返回 `submitted_unconfirmed`——真相不可知，可能已提交。

此时**唯一**安全的重试方式是：**用同一个 `client_order_id` 原样重发**
（幂等台账兜底）。换新 id 重下 = 真的重复下单。前端与 MCP 工具都会显式提示这点。

`client_order_id` 必须是 `gl-<UUID v7>`，格式不符会被受控端直接拒单
（`invalid_params`）。本工程自行实现 UUID v7（见 `clients/trader.py`），
已用 20000 个样本对照受控端正则验证通过。

## 7. 自检

```bash
python -m uvicorn quant_desk.api.app:app --port 18788   # 终端 A
python scripts/e2e_check.py                            # 终端 B
```

`e2e_check.py` 会起一个**模拟受控端**跑通全链路，覆盖 10 个断言：
UUIDv7 合规性、握手序列、RPC 往返、信封字段无损、dry_run 拦截且不触达受控端、
只读方法白名单、离线降级 503 等。

### 单元测试（不需要起服务）

```bash
pip install -e ".[dev]"
pytest tests/                     # 870 passed / 5 skipped，约 1 分钟
```

覆盖 UUIDv7 格式/唯一性/版本位、风控四道闸门全分支、TraderHub 握手/RPC/超时/离线/白名单、
RpcResult 信封解析（含 submitted_unconfirmed）、FQGate 参数校验与返回归一化、
MarketService 兜底（FQGate 挂→受控端→两者都挂）、backtest K 线归一化、config 环境变量解析。

## 8. 目录

```
src/quant_desk/
├── clients/    fqgate.py · trader.py · market.py（聚合 + 兜底）
├── relay/      hub.py · ws.py（/api/trader-tunnel）
├── risk/       gate.py（四道闸门）
├── backtest/   engine.py（backtrader + 组合回测）
├── advice/     models · store · service · settle（建议台账 + T+N 结算）
├── monitor/    rules · engine（6 种规则 + 巡检 + 防骚扰）
├── memory/     models · store · service（三视图 + incident 不可删）
├── trust/      信任阶梯 L1-L4 + 护栏指标 + 自动降级
├── api/        app.py（工作台 REST/WS）
├── mcp_server.py（Octop 用的 MCP 工具）
└── cli.py
tests/          pytest 单元测试（870 passed / 5 skipped）
web/            Vue3 + Element Plus + ECharts 工作台
scripts/        e2e_check.py · install_mcp.py · install_octop.py
```

## 9. CLI

```bash
# 启动后端
quant-desk serve [--port 18788]

# 查询（调后端 REST，不直连 FQGate/受控端）
quant-desk query health                         # 系统状态
quant-desk query risk                           # 风控配置 + 当日已用额度
quant-desk query balance                        # 资金账户
quant-desk query position                       # 持仓
quant-desk query orders                         # 未成交委托
quant-desk query filled                         # 已成交委托
quant-desk query quote USHA600000 000001        # 实时快照
quant-desk query klines --code 600000 --count 120  # K 线

# 下单 / 撤单（强制过风控闸门）
quant-desk order buy  600000 100 --price 8.5
quant-desk order sell 600000 100 --price 8.6
quant-desk order cancel --entrust-no 12345
# 重发未确认委托：复用原 client_order_id（幂等台账兜底）
quant-desk order buy 600000 100 --price 8.5 --client-order-id gl-0199f3c1-...

# 回测
quant-desk backtest 600000 --strategy sma_cross --count 500
quant-desk backtest 600000 --strategy rsi_reversal --params '{"period":14,"oversold":25}'

# MCP Server（供 Octop 调用）
quant-desk mcp
```

## 10. REST API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 系统状态（行情/受控端/风控） |
| GET | `/api/risk` | 风控配置与当日已用额度 |
| GET | `/api/market/health` | FQGate 健康检查 |
| POST | `/api/market/quote` | 实时快照（FQGate→受控端兜底） |
| POST | `/api/market/klines` | 历史 K 线（FQGate→受控端兜底） |
| GET | `/api/trader/balance` | 资金账户 |
| GET | `/api/trader/position` | 当前持仓 |
| GET | `/api/trader/orders-active` | 未成交委托 |
| GET | `/api/trader/orders-filled` | 已成交委托 |
| GET | `/api/trader/settlement` | 结算单（?date_range=） |
| GET | `/api/trader/watchlist` | 自选股 |
| GET | `/api/trader/accounts` | 资金账号列表 |
| POST | `/api/trader/query-order` | 查单（client_order_id 或 entrust_no） |
| GET | `/api/trader/tools` | 受控端工具清单 |
| POST | `/api/trader/switch-account` | 切换资金账号 |
| POST | `/api/trader/call` | 透传只读方法（白名单限制） |
| POST | `/api/order` | 下单（**必须带 `advice_id`**，且建议须为 accepted；无 advice_id 返回 400 并写 `local_audit`） |
| POST | `/api/order/cancel` | 撤单 |
| POST | `/api/order/confirm-external-cancel` | 两步确认撤单 |
| GET | `/api/backtest/strategies` | 可用策略列表 |
| POST | `/api/backtest` | 跑一次回测 |
| POST | `/api/backtest/portfolio` | 组合级回测（多标的） |
| GET | `/api/advice` | 建议列表（?date=&date_from=&date_to=&status=&symbol=&with_outcome=true） |
| POST | `/api/advice` | 创建建议 |
| GET | `/api/advice/{id}` | 建议详情 + 证据链 + 结算 |
| POST | `/api/advice/{id}/decide` | 用户决策（accept/reject；accept 必带 nonce+pin） |
| GET | `/api/advice/stats` | 周/月统计（?period=week） |
| GET | `/api/review/daily` | 当日复盘卡（?date=；本机按需计算，`schedule` 说明未接定时任务） |
| GET | `/api/review/week` | 周报「说过 vs 做过」（?date= 取所在周；建议数与委托数分开算） |
| POST | `/api/advice/expire` | 清理过期建议 |
| GET | `/api/alerts` | 告警历史 |
| POST | `/api/alerts` | 创建告警 |
| POST | `/api/alerts/{id}/ack` | 确认告警已读 |
| GET/POST | `/api/alerts/rules` | 监控规则 CRUD |
| DELETE | `/api/alerts/rules/{id}` | 删除监控规则 |
| GET | `/api/memory` | 记忆列表（?category=&include_expired=&all_owners=true 不分空间） |
| POST | `/api/memory` | 创建记忆 |
| PUT | `/api/memory/{id}` | 更新记忆 |
| DELETE | `/api/memory/{id}` | 删除记忆（incident 不可删；?all_owners=true 删任意空间） |
| GET | `/api/trust` | 信任等级/进度/护栏指标 |
| WS | `/api/ws/events` | 实时事件流 |
| WS | `/api/trader-tunnel` | 受控端长连接（relay） |

## 11. 已知边界

- guling-trader 的 GUI 自动化（同花顺 xiadan RPA）是 **Windows-only** 且依赖 OCR，
  本质脆弱；XTP / QMT / 长城 / 通达信后端在其源码中标注为「模板或占位、未经验证」。
- FQGate 主程序闭源、正式版安装包自生成日起 **30 天有效期**，到期需更新。
- 回测的净值曲线按逐 bar `broker.getvalue()` 记录，未接入分红送股事件。
- 组合级回测已提供（`POST /api/backtest/portfolio`）；多标的调度与批量任务编排尚未实现。
