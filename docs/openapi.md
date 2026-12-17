# QuantDesk OpenAPI / REST 接口说明

这份文档回答四个问题：怎么访问本机 OpenAPI、本机鉴权与错误信封长什么样、有哪些端点分组、它和 MCP 是什么关系。

> 单一事实源：`quant-desk/src/quant_desk/api/app.py`（`create_app()`，`app = create_app()`）与 `api/routers/*.py`、`config.py`。
> 本文的路由前缀与数量按源码整理；**本文与源码不一致时以源码为准**。MCP 工具清单见 `docs/mcp-tools.md`。

## 1. 访问方式

FastAPI 实例：`app = FastAPI(title="QuantDesk", version="0.1.0", lifespan=lifespan)`（`app.py:1193`），未覆盖 `docs_url` / `openapi_url`，因此使用 FastAPI 默认路径：

| 路径 | 用途 |
| --- | --- |
| `GET /openapi.json` | 机器可读的 OpenAPI schema（前端/客户端生成用） |
| `GET /docs` | Swagger UI 交互文档 |
| `GET /redoc` | ReDoc（FastAPI 默认附带） |

地址口径：`http://127.0.0.1:<本机引擎端口>`。端口来自 `config.py` 的 `QD_API_PORT`（默认 **18788**）；`quant-desk/README.md` 的启动命令是：

```bash
python -m uvicorn quant_desk.api.app:app --port 18788
# 等价 CLI：quant-desk serve [--port 18788]
```

若本机通过环境变量改过 `QD_API_PORT` 或启动参数换了端口，**以本机引擎实际监听端口为准**，上面的 18788 只是默认值，不要写死到外部客户端里。校验方式：`curl -s "http://127.0.0.1:<端口>/api/health"`。

## 2. 本机约束与鉴权

本工程是**单机优先**：业务数据不出网，引擎监听回环。

| 约束 | 源码依据 | 说明 |
| --- | --- | --- |
| 回环监听 | `config.py::ApiConfig.host`，默认 `QD_API_HOST=127.0.0.1`；`app.py` 注释要求 `host="127.0.0.1"` | 不要把端口暴露到局域网/公网。MCP Server 也只连 `127.0.0.1` |
| CORS 白名单 | `config.py::ApiConfig.cors_origins` → `CORSMiddleware` | 只放通本机 dev / 桌面端来源（如 `5173`、`5183`、`5199`、`tauri://localhost`） |
| 本机令牌 | `X-KK-Local-Token` header，与环境变量 `KK_LOCAL_TOKEN` 比对（hmac） | 游客离线 AI 入口 `/api/local/chat` 等端点在设置令牌后强制校验，不匹配返回 `401 {"detail":"invalid local token"}` |
| 只读方法白名单 | `app.py` 的 `/api/trader/call` | 非只读方法返回 `403 detail="只允许只读方法：..."` |
| 游客能力边界 | `/api/local/chat` | 仅 `help` / `diagnose`，禁止 trade/review/scan/briefing/risk_check，不返回建议卡片；游客态零出网 |
| GUEST → PERSON | `/api/local/adopt/preview`、`/api/local/adopt` | 预览可匿名；导入必须登录态（PERSON），否则 `403` |
| 外部地址限制 | `/api/runtime/endpoints` | 只接受 `http://127.0.0.1:` / `http://localhost:` / `http://[::1]:`，其他返回 `400 detail="仅允许本机回环地址…"` |
| 内核未就绪降级 | `guard_core_ready` 中间件 | 非健康/非本地同步路径的写请求直接 `503`，避免半可用状态下误下单 |
| 不在 OpenAPI 中 | `presence.py::register_presence_api` | `/api/presence/credentials`、`/api/presence/status` 带 `include_in_schema=False`，不会出现在 `/openapi.json` |

注意：REST API 没有面向公网的账号体系。「能连到本机端口」即视为本机授信，因此**本机端口防火墙与进程隔离就是安全边界**。

## 3. 错误信封格式

源码**不是**统一的 `{"error": ...}` 信封：主流是 FastAPI 的 `HTTPException(detail=...)`，复杂错误把结构化对象放进 `detail`；部分业务失败放在 HTTP 200 的响应体里。

| 场景 | HTTP | 响应体形态 | 源码位置 |
| --- | --- | --- | --- |
| 普通 `HTTPException(404/400/403, "文本")` | 4xx | `{"detail": "文本"}` | `app.py` 各路由 |
| 风控闸门拒绝（`GateDecision.to_detail()`） | 由决策给状态 | `{"detail": {"code": "...", "message": "..."}}` | `local/order_gate.py:47`，`app.py:2066/2212` |
| 合约闸门拒绝 | 400 | `{"detail": {"code": "...", "message": "...", "violations": [...]}}` | `app.py:2088` 等 |
| 契约校验失败 `ManifestError` | 422 | `{"detail": {"code": "...", "message": "...", "field": "..."}}` | `app.py:1209` 异常处理器 |
| 内核未就绪写请求 | 503 | `{"code": "CORE_UNAVAILABLE", "msg": "内核服务未就绪", "detail": "..."}` | `app.py:1197` 中间件（**无 `detail` 包裹**） |
| LLM 连通性测试失败 | 200 | `{"ok": false, "error": "..."}` | `app.py:2778` 附近 |
| 因子报告单项失败 | 200 | 报告内对应项带 `"error"`（样本不足/参数非法），不清空整份报告；多因子横评单行标 `status="error"` + `errors`，不影响其他因子 | `routers/factor.py` 文件头 + `factor.py` |

数据类错误的 HTTP 语义（`docs/features.md` / `docs/data-capabilities.md` 的失败显性哲学）：

- 行情源不可用 → **503**（`MarketUnavailable`），不是返回 0；
- 参数非法 → **400**；无 K 线 / 资源不存在 → **404**；
- 写请求超时映射为 `submitted_unconfirmed`（结果不可知），禁止换新 `client_order_id` 重发；
- 算不出的指标显示「判不了」，读不到的数据报错而不是 0。

MCP 层会把 HTTP ≥ 400 转成 `RuntimeError("HTTP <code>: <resp.text[:300]>")`，再由各工具返回中文提示，不吞错误（见 `docs/mcp-tools.md` 第 4 节）。

## 4. 端点分组概览

### 4.1 拆出的路由模块（`api/routers/`）

| 文件 | 主要前缀 | 路由数 | 覆盖 |
| --- | --- | --- | --- |
| `market.py` | `/api/market/*` | 18 | 行情快照/K线/盘口/成交/日历/目录、登录与扫码、会话销毁 |
| `advice.py` | `/api/advice/*`、`/api/review/*`、`/api/confirm/*`、`/api/signals/*`、`/api/alerts/*`、`/api/memory/*`、`/api/trust` | 31 | 建议台账、复盘、确认闸门、信号、告警、记忆、信任阶梯 |
| `strategy.py` | `/api/strategy/*`、`/api/allocation*` | 28 | 策略 CRUD/生成/版本/回测/衰减/风控检查、资金分配 |
| `data_capability.py` | `/api/data/*` | 21 | 能力矩阵、探测、Providers、日历、板块、本地仓、质量事件、派生、文件导入 |
| `local_sync.py` | `/api/local/sync/*`、`/api/local/sync-outbox/*` | 13 | 本机同步游标、冲突处理、outbox 状态与运维 |
| `local_pulse.py` | `/api/paper-trading/*`、`/api/local-pulse/*` | 10 | 模拟盘买卖/结算/出入金、权益曲线、委托分布、转实盘资格 |
| `backtest.py` | `/api/backtest/*` | 6 | 单标的/组合回测、过拟合与成本拖拽分析、参数扫描 |
| `factor.py` | `/api/factor/*` | 8 | 因子清单、IC/IR、分层回测、滚动样本外、一页式报告、多因子横评、多标的横截面 IC/报告（见 4.3） |
| `strategy_plaza.py` | `/api/strategy-plaza/*` | 4 | 策略广场浏览、发布、导入 |

路由在 `app.py` 中通过 `include_router(...)` 挂载；上表数量按 `@router.<method>` 装饰器统计，新增路由后以源码为准。

### 4.2 内联在 `app.py` 的主要端点

| 前缀 | 代表路径 |
| --- | --- |
| 系统 / 风控 | `GET /api/health`、`GET /api/risk`、`GET /api/risk/overview`、`GET /api/risk/events`、`GET/PUT /api/risk/control` |
| 渠道 / 网关 | `GET /api/trade-channels`、`GET/POST /api/trade-config`、`GET /api/local-gateways/status`、`GET /api/runtime/providers`、`GET/POST /api/runtime/endpoints` |
| 账户 / 委托 / 下单 | `GET /api/trader/{balance,position,orders-active,orders-filled,watchlist,accounts,settlement}`、`POST /api/trader/query-order`、`POST /api/trader/call`、`POST /api/order`、`POST /api/order/cancel`、`POST /api/order/confirm-external-cancel` |
| 多账户 | `GET/POST /api/accounts`、`PUT/DELETE /api/accounts/{slot}`、`POST /api/accounts/{slot}/switch` |
| 紧急处置 | `POST /api/emergency/{all-stop,all-close,cancel,tighten}`、`GET /api/emergency/audit` |
| 运行实例 | `GET/POST /api/runs`、`GET/POST/DELETE /api/runs/{run_id}`、`POST /api/runs/{run_id}/{stop,tick}`、`GET /api/run/channels` |
| 本机离线 AI / 设置 / 运维 | `POST /api/local/chat`、`GET/PUT /api/local/settings`、`/api/local/adopt*`、`/api/local/ops/*` |
| AI / 聊天 | `POST /api/ai/predict`、`POST /api/ai/risk-scan`、`POST /api/chat`、`GET/PUT /api/llm/config`、`POST /api/llm/test` |
| WebSocket | `/api/ws/events`（事件推送）；relay 的 `ws_router` 也挂在 app 上 |

### 4.3 因子端点（新增，`routers/factor.py`）

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/api/factor/factors` | 内置因子清单 + 参数说明（前端下拉用，不在客户端写死） |
| `POST` | `/api/factor/ic` | IC / IR 分析 |
| `POST` | `/api/factor/layered` | 分层回测 |
| `POST` | `/api/factor/oos` | 滚动样本外检验 |
| `POST` | `/api/factor/report` | 一页式报告：IC + 分层 + 滚动 OOS 合并，任一项失败只在自己那项带 `error` |
| `POST` | `/api/factor/compare` | 多因子横评：同一标的同区间比较各内置因子 IC/滚动 IR/分层单调（`factors` 留空=全部内置），不排序不标最优；单个因子失败只在该行带 `errors` |
| `POST` | `/api/factor/cross-section/ic` | 多标的横截面 IC（`codes` 为必填 list，取数失败标的列在 `failures`，不静默丢弃） |
| `POST` | `/api/factor/cross-section/report` | 多标的横截面一页式报告：横截面 IC + 分层，各自独立带 `error` |

实现约定：计算走纯函数 `quant_desk.factor`（无 I/O、不撮合、不落库），用 `asyncio.to_thread` 避免长计算堵住事件循环；取数统一走 `_strict_backtest_klines`，沿用「行情不可用 503 / 无 K 线 404 / 参数非法 400」语义。对应 MCP 工具已补齐（`factor_list` / `factor_ic` / `factor_layered` / `factor_oos` / `factor_report` / `factor_compare` / `factor_cross_section_ic` / `factor_cross_section_report`，均只读纯计算，见 `docs/mcp-tools.md` 1.16；以 `mcp_server.py` 为准）。

## 5. MCP 与 OpenAPI 的关系

`mcp_server.py` 文件头写得很明确：本进程**不直连** FQGate / guling-trader，而是调用本机 QuantDesk API：`http://127.0.0.1:<QD_API_PORT>`（默认 18788，与 `config.py` 同源）。

```
Octop / AI 客户端 ──stdio──> mcp_server.py ──httpx──> 127.0.0.1:18788 (FastAPI)
Web 工作台 / CLI ──────────────────────────────────> 同一个 FastAPI
                                                        │
                                               风控闸门 / 会话状态 / 回环令牌
```

- **同一套 API**：MCP 工具本质上是 REST 端点的薄封装，工具表里的「后端」列就是它打的 OpenAPI 路径。
- **同一套风控闸门**：下单必须经过 `/api/order` 与建议确认闭环；不存在「AI 绕过风控下单」的旁路。
- **发布节奏不同**：FastAPI 新增路由后会自动出现在 `/openapi.json`，但 MCP 工具必须在 `mcp_server.py` 里显式加 `@mcp.tool()` 才会暴露（`/api/factor/*` 已对应 `factor_*` 工具，但新增路由仍需手动补 `@mcp.tool()`）。核对工具清单请跑 `python docs/scripts/export_mcp_tools.py`。
- **文档分工**：路径、鉴权、错误信封看本文；工具名、参数、副作用分级看 `docs/mcp-tools.md`。
