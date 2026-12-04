# 交易通道：KKTrade（2.0.1）

这份文档回答三个问题：桌面端能用哪些通道、每条通道要什么前置才能真正发包、界面上的阻断原因怎么修。

> 单一事实源：`quant-desk/src/quant_desk/trading/specs.py`（协议规格）、`trading/pregate.py`（就绪探测）、`clients/kktrade.py`（网关客户端）、`api/app.py::_channel_enablement`（启用前置）。本文与代码不一致时以代码为准。

## 一、桌面端能用的实盘通道

| code | 显示名 | 桌面端可选 | 市场码 | 下单能力 | 幂等键 |
| --- | --- | --- | --- | --- | --- |
| `fqgate` | KKTrade 本机交易网关 | 是 | 沪 `XSHG` / 深 `XSHE` / 北 `XBEI` | buy / sell / cancel + 三类查询 | `client_order_id` |
| `guling` | guling-trader（2.0.1 起停用） | 否 | — | 仅保留历史记录读取 | — |
| `qmt` | miniQMT / xtquant | 否（规划中） | `SH` / `SZ` | 规划中 | `client_order_id` |
| `paper` | 纸面模拟 | 否（内部用） | `SH` / `SZ` / `BJ` | 全能力，但永远 dry_run | `client_order_id` |

`fqgate` 是 **兼容别名**：内部保留历史通道码，语义已经是 KKTrade 本机交易网关，UI 统一显示 `KKTrade`。这样不用一次性迁移数据库里的历史运行记录与前端路由。

## 二、KKTrade 网关契约

| 项 | 值 |
| --- | --- |
| 地址 | `QD_KKTRADE_URL`，默认 `http://127.0.0.1:17800` |
| 超时 | `QD_KKTRADE_TIMEOUT`，默认 15 秒 |
| 鉴权 | 本机头 `X-KK-Local-Token`；令牌默认读 `%LOCALAPPDATA%\KK\KKTrade\local_token`，可用 `QD_KKTRADE_TOKEN` / `QD_KKTRADE_TOKEN_FILE` 覆盖 |
| 账户 | `QD_KKTRADE_ACCOUNT_ID` 可指定；未指定时读 `/v1/status` 的当前账户 |
| 下单 | `POST /v1/orders`，返回 HTTP 202；字段 `client_order_id/symbol/side/position_effect/qty/price/order_type/time_in_force/account_id` |
| 撤单 | `POST /v1/orders/{gateway_order_id}/cancel`，body 带 `cancel_request_id` 与 `reason` |
| 查单 | `GET /v1/orders/lookup?client_order_id=...` 或按委托号在活动委托里匹配 |

### 2.1 只接受限价单

`order_type` 目前固定 `LIMIT`，空价或市价单会被客户端直接拒绝。紧急全平走"最新价转限价"，取不到价就不发单、计入 `no_price`，绝不凭猜的价格下单。

### 2.2 两道实盘开关

- 客户端侧：`QD_KKTRADE_ALLOW_LIVE`（也可在「渠道管理」卡片打开，持久化到 `settings.data_dir/trade_config.json`）。
- 网关侧：`KKTRADE_ALLOW_LIVE=1`。

任一未开都只做 dry-run。kktrade 的 dry-run 返回 HTTP 202 + `gateway_order_id=None` + `reject_reason=DRY_RUN...`，客户端会映射成失败 `kktrade_dry_run`，**绝不冒充成功**。

### 2.3 超时语义

写请求超时映射为 `submitted_unconfirmed`：结果不可知，禁止换 `client_order_id` 重发，必须先用同一个 id 查单。

### 2.4 PreGate 判定（`KKTradePreGate`）

并发探 `GET /v1/health` 与 `GET /v1/status`，四个字段：

| 字段 | 来源 |
| --- | --- |
| `gateway_reachable` | `/v1/health` 可达 |
| `channel_healthy` | `status.running` |
| `account_ready` | `status.loggedIn && status.selectedAccountId` |
| `live_ready` | `status.liveReady && status.allowLive` |

状态映射：网关不可达 → `not_available`；账户未就绪 → `login_required`；通道或写单开关未就绪 → `query_blocked`；全绿 → `ready`。

## 三、guling-trader 为什么停用

2.0.1 起实盘统一走 kktrade，客户端不再拉起 guling-trader，`GULING_SPEC.desktop_supported=False`，`LIVE_CHANNELS` 只保留 `fqgate`。历史 guling 运行记录仍可读取，但不能新建实盘运行。

## 四、就绪自检

```bash
curl -s "http://127.0.0.1:18788/api/trade-channels?force=true"
curl -s "http://127.0.0.1:18788/api/local-gateways/status"
```

`/api/local-fqgate/status` 仍保留为兼容路径，返回 kkdate/kktrade 状态并标记 `deprecated: true`；`/api/local-fqgate/launch` 已不再拉起任何外部进程。
