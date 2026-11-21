# 交易通道：FQGate 与 guling-trader

这份文档回答三个问题：桌面端能用哪些通道、每条通道要什么前置才能真正发包、界面上的阻断原因怎么修。

> 所有结论都来自引擎里的单一事实源 `quant-desk/src/quant_desk/trading/specs.py`（协议规格）、`trading/pregate.py`（就绪探测）与 `api/app.py::_channel_enablement`（启用前置）。如果你发现本文与代码不一致，以代码为准，并欢迎提 Issue。

## 一、桌面端能用哪两条

| code | 显示名 | 桌面端可选 | 市场码 | 下单能力 | 幂等键 |
| --- | --- | --- | --- | --- | --- |
| `fqgate` | FQGate 插件交易 | 是 | 沪 `XSHG` / 深 `XSHE` / 北 `XBSE` | buy / sell / cancel / modify / batch / ticket + 三类查询 | `clientRequestId` |
| `guling` | guling-trader 主通道 | 是 | 沪 `USHA` / 深 `USZA` | buy / sell / cancel + 三类查询（**不支持**改单 / 批量 / ticket） | `client_order_id` |
| `qmt` | miniQMT / xtquant | 否（规划中） | `SH` / `SZ` | buy / sell / cancel / modify + 查询 | `client_order_id` |
| `paper` | 纸面模拟 | 否（内部用） | `SH` / `SZ` / `BJ` | 全能力，但永远 dry_run | `client_order_id` |

`qmt` 与 `paper` 在协议表里已定义，但 `desktop_supported=False`，桌面端不暴露；想接 miniQMT 需要券商开户验资与 xtquant 环境。

## 二、FQGate：一个进程，两个角色

### 2.1 行情侧

| 项 | 值 |
| --- | --- |
| 地址 | `QD_FQGATE_URL`，默认 `http://127.0.0.1:17281` |
| 超时 | `QD_FQGATE_TIMEOUT`，默认 6 秒 |
| 用途 | K 线、实时行情；断线时引擎兜底取数，回测可退回随包样例日线（并在返回值里标注 `offline_sample`，不伪装成真实行情） |

### 2.2 交易侧（`clients/fqgate_trade.py`）

- **只接受限价单**：委托必须带价，空价或市价单会被拒绝。紧急全平走"最新价转限价"，取不到价就不发单、计入 `no_price`，绝不凭猜的价格下单。
- **撤单必须带 `security{market,code}`**，市场码用 `XSHG` / `XSHE` / `XBSE`（注意北交所这里是 `XBSE`，与行情侧的 `XBEI` 不是一个码）。
- **`price` / `amount` 必须是字符串**（ASCII 十进制），传数字类型会被契约校验拦掉。
- **幂等键 `clientRequestId`**：8–128 位可打印 ASCII；同一个请求重发必须复用同一个 id。
- **实盘发包开关**：`QD_FQGATE_TRADE_ALLOW_LIVE`。用环境变量设死时界面显示"被环境钉住"；不设时可在「渠道管理」卡片里打开，值持久化到 `settings.data_dir/trade_config.json`，翻转即时生效、无需重启，并写审计（`trade_config.allow_live`）。
- **程序化下单令牌**：`QD_CHANNEL_TOKEN`（请求头 `X-Channel-Token`）。为空时程序化入口 `/api/order/channel` 一律 503；人工 `/api/order` 走 advice 门禁 + 登录态，不受这个令牌影响。桌面壳启动引擎时会自动生成令牌，所以单机用户通常看不到这条阻断。

### 2.3 PreGate 判定

读 FQGate 的 `/v2/trade/client/state`：`loggedIn` 为真、且 `xiadan` / `query` 可用，才算就绪。同花顺里没登录、或选中「模拟炒股」这类未登录账户时，查询接口返回 `501 host_limited`，引擎会**强制 dry_run**——即使 `ALLOW_LIVE=1` 也不发包。

## 三、guling-trader：WS 反向接入

guling-trader 不监听 HTTP，而是作为 WS 客户端连到引擎：

| 项 | 值 |
| --- | --- |
| 接入点 | 在 guling-trader 里把 `ws_endpoint` 填 `127.0.0.1:18788`，它会自动补全成 `ws://127.0.0.1:18788/api/trader-tunnel` |
| 端口复用 | relay 与工作台 API 共用 18788，单进程单端口；确有隔离需要再改 `QD_RELAY_PORT` |
| 配对码 | `QD_PAIR_TTL`，默认 300 秒 |
| RPC 超时 | `QD_RPC_TIMEOUT` 默认 30 秒，必须**大于** guling 侧的 `CALL_TIMEOUT_SECS=25`，否则 relay 会先放弃，把"结果不可知"误报成"未提交" |
| 就绪判定 | PreGate 只看 `hub_online`：guling 没连上 relay 就是未就绪 |
| 幂等 | `client_order_id`，格式 `gl-<uuid v7>`；`submitted_unconfirmed` 状态下**禁止换 id 重发** |

guling 的默认 `dry_run=True`，接真实柜台前请先跑预演。

## 四、就绪自检：一条命令看全

```bash
curl -s "http://127.0.0.1:18788/api/trade-channels?force=true"
```

返回每个通道的 `spec`（能力声明）、`pregate`（探测结果）、`enablement`：

| 字段 | 含义 |
| --- | --- |
| `enablement.ready` | 无阻断项时为 `true` |
| `enablement.blockers` | 人话阻断原因，界面直接展示 |
| `enablement.blocker_codes` | 机器可读码，界面据此区分"硬阻塞"与"预演态" |
| `enablement.warnings` | 只提示风险、不阻断（如风控仍 dry_run） |

界面上把每条通道显示成三态：**可启动实盘**（ready）/ **可预演**（能下单不发真实包）/ **不可用**。

其他有用的只读接口：

- `GET /api/health`：行情是否连上、本机交易端是否在跑、relay 会话数、风控摘要
- `GET /api/local-fqgate/status`：FQGate.exe 是否在运行、发现的 exe 路径（不会自动启动）
- `POST /api/local-fqgate/launch`：用户点「启动 FQGate.exe」时才拉起，找不到就返回 `exe_not_found`，提示去装或设 `QD_FQGATE_EXE_PATH`
- `GET /api/trade-config`：实盘发包开关当前值 + `envOverride`（是否被环境变量钉住）

## 五、阻断原因对照表

| 现象（界面原文） | 机器码 | 触发条件 | 怎么修 |
| --- | --- | --- | --- |
| `QD_CHANNEL_TOKEN 未配置：程序化下单入口 /api/order/channel 会 fail-closed（503）；人工下单不受影响` | `token_missing` | 引擎不是由桌面壳拉起，或手动清空了环境变量 | 用桌面壳启动引擎（它会自动生成）；自建部署则显式设置 `QD_CHANNEL_TOKEN` |
| `QD_FQGATE_TRADE_ALLOW_LIVE=false：只预演不发包` | `allow_live_off` | 默认为关；或环境变量显式设为 false | 在「渠道管理」FQGate 卡片打开「实盘发包」；若改环境变量则要重启引擎 |
| `PreGate 未就绪：<原因>` | `pregate_blocked` | FQGate 侧：未登录 / 模拟炒股账户 / 查询不可用；guling 侧：没连上 relay | FQGate：在交易端登录真实账户后刷新；guling：在 guling 里配对并确认 `hub_online` |
| `ContractGate 尚未在该通道下单路径强制生效`（warnings） | — | 契约校验未覆盖该路径 | 不阻断，但属于待补项，提 Issue 跟踪 |
| `QD_RISK_DRY_RUN=true：风控只判定不拦截`（warnings） | — | 风控默认 dry_run | 确认风控参数（`QD_RISK_SYMBOLS` / `QD_RISK_MAX_ORDER_VALUE` / `QD_RISK_DAILY_CAP` / `QD_RISK_MAX_QTY`）后再关 dry_run，不要空参数直接放行 |

PreGate 状态文案：`ready` 就绪、`login_required` 需登录交易端、`not_available` 未实现 / 不可用、`blocked` 被阻断。

## 六、为什么坚持 fail-closed

通道未就绪、策略不存在、实例重复运行时，引擎不再"尽力而为"，而是直接拒绝，并把断在哪一段写清楚。理由很直接：量化系统最危险的失败不是算错，而是**算不出来却装作算出来了**——行情断了显示旧价、下单没发出去显示"已成交"，用户只有在下单之后才发现。

所以这里的取舍是：宁可让用户看到"不可用 + 原因 + 修法"，也不给一个看起来成功的假动作。

## 七、想接入新通道

1. 在 `quant-desk/src/quant_desk/trading/specs.py` 加一个 `TradeChannelSpec`：声明 `capabilities`、市场码、幂等键与正则、`price`/`amount` 类型、是否要求撤单带 `security`；
2. 在 `trading/pregate.py` 实现对应的 PreGate 类，按 `live_required_pregate_fields` 给出放行必须为真字段；
3. 接受方实现（如 `clients/fqgate_trade.py` 形态）放进 `clients/`，由 `api/app.py` 按 code 取用；
4. **不要**绕过 `RiskGate` 与 `ContractGate`：风控闸门是人工可控的最后一道护栏，任何"临时放开"的旁路都会在下一次事故里被证明是错的。

新增通道只加一个 spec 实例即可，校验框架不用动；桌面端要可见的话再置 `desktop_supported=True`。
