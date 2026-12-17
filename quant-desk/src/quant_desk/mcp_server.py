"""QuantDesk MCP Server —— 给 Octop（Layer 5）调用的统一工具集。

Octop 已内置 ``fastmcp``/``mcporter`` 技能，因此本模块只需以 **stdio** 暴露 MCP 工具，
即可在 Octop 的 Agent 对话里直接查行情、看持仓、下单、跑回测。

本进程不直连 FQGate / guling-trader，而是调用本机 QuantDesk API（默认
``http://127.0.0.1:<QD_API_PORT>``，与 config.py 同源，现为 18788）——这样 MCP、
Web 工作台、CLI 三条入口共用同一套风控闸门与会话状态，不会出现「AI 绕过风控下单」的旁路。
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx


def _make_server(name: str):
    """兼容 MCP SDK v1（FastMCP）与 v2（MCPServer，FastMCP 已更名）。

    Octop 侧只关心 stdio 上的 MCP 协议，服务端用哪个大版本无所谓，
    因此这里按「装了哪个就用哪个」自动适配，避免锁死版本。
    """
    try:  # v1.x
        from mcp.server.fastmcp import FastMCP
        return FastMCP(name)
    except ImportError:
        pass
    try:  # v2.x
        from mcp.server.mcpserver import MCPServer
        return MCPServer(name)
    except ImportError as exc:
        raise SystemExit(
            "缺少 MCP SDK，请先安装：pip install -e .  （依赖 mcp>=1.9）"
        ) from exc

logger = logging.getLogger(__name__)


def _default_api_base() -> str:
    """端口从 config 单一事实源读取，杜绝 8788/18788 漂移。"""
    from .config import get_settings
    port = get_settings().api.port
    return f"http://127.0.0.1:{port}"


API_BASE = os.environ.get("QD_API_BASE", _default_api_base()).rstrip("/")
_TIMEOUT = float(os.environ.get("QD_MCP_TIMEOUT", "35"))

mcp = _make_server("quant-desk")


def _hint(exc: Exception) -> str:
    return f"{exc}｜请确认 QuantDesk 服务已启动（quant-desk），或设置 QD_API_BASE"


async def _get(path: str, params: dict[str, Any] | None = None) -> Any:
    async with httpx.AsyncClient(base_url=API_BASE, timeout=_TIMEOUT) as c:
        resp = await c.get(path, params=params)
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json()


async def _post(path: str, payload: dict[str, Any]) -> Any:
    async with httpx.AsyncClient(base_url=API_BASE, timeout=_TIMEOUT) as c:
        resp = await c.post(path, json=payload)
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json()


async def _delete(path: str) -> Any:
    async with httpx.AsyncClient(base_url=API_BASE, timeout=_TIMEOUT) as c:
        resp = await c.delete(path)
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def _fmt(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


# --- 系统 -------------------------------------------------------------------

@mcp.tool()
async def desk_status() -> str:
    """查看 QuantDesk 整体状态：行情网关是否在线、受控端是否在线、风控配置。

    任何交易类操作前都应先调它——受控端离线时下单会直接 503。
    """
    try:
        return _fmt(await _get("/api/health"))
    except Exception as exc:
        return f"获取状态失败：{_hint(exc)}"


@mcp.tool()
async def risk_status() -> str:
    """查看当前风控闸门配置与当日已用额度（dry_run 开启时所有下单只审计不提交）。"""
    try:
        return _fmt(await _get("/api/risk"))
    except Exception as exc:
        return f"获取风控状态失败：{_hint(exc)}"


# --- 行情 -------------------------------------------------------------------

@mcp.tool()
async def market_quote(securities: list[str], market_group: str = "cn") -> str:
    """查询实时行情快照。

    securities: 证券代码列表，形如 ["USHA600000"] 或 ["600000"]（沪A=USHA，深A=USZA）
    market_group: 市场分组，默认 cn
    """
    try:
        return _fmt(await _post("/api/market/quote",
                                {"securities": securities, "market_group": market_group}))
    except Exception as exc:
        return f"查询行情失败：{_hint(exc)}"


@mcp.tool()
async def market_klines(market: str, code: str, count: int = 120,
                        interval: str = "day", adjust: str = "forward") -> str:
    """查询历史 K 线。

    market: 沪A=USHA，深A=USZA
    code: 6 位代码，如 600000
    adjust: ""=不复权，forward=前复权，backward=后复权
    """
    try:
        return _fmt(await _post("/api/market/klines", {
            "market": market, "code": code, "count": count,
            "interval": interval, "adjust": adjust}))
    except Exception as exc:
        return f"查询 K 线失败：{_hint(exc)}"


@mcp.tool()
async def market_trading_status(market: str, code: str) -> str:
    """查询证券交易状态（停牌/交易中/集合竞价等）。

    market: 沪A=USHA，深A=USZA
    code: 6 位代码
    """
    try:
        return _fmt(await _post("/api/market/trading-status",
                                {"market": market, "code": code}))
    except Exception as exc:
        return f"查询交易状态失败：{_hint(exc)}"


@mcp.tool()
async def market_depth(securities: list[str]) -> str:
    """查询五档盘口。

    securities: 证券标识列表，形如 ["USHA600000"]（前 4 字符为市场码）
    """
    try:
        return _fmt(await _post("/api/market/depth", {"securities": securities}))
    except Exception as exc:
        return f"查询盘口失败：{_hint(exc)}"


@mcp.tool()
async def market_tick(market: str, code: str) -> str:
    """查询普通成交明细。"""
    try:
        return _fmt(await _post("/api/market/tick",
                                {"market": market, "code": code}))
    except Exception as exc:
        return f"查询成交明细失败：{_hint(exc)}"


@mcp.tool()
async def market_corporate_action(market: str, code: str) -> str:
    """查询除权除息数据。"""
    try:
        return _fmt(await _post("/api/market/corporate-action",
                                {"market": market, "code": code}))
    except Exception as exc:
        return f"查询除权除息失败：{_hint(exc)}"


@mcp.tool()
async def market_intraday(market: str, code: str) -> str:
    """查询当日分时数据。"""
    try:
        return _fmt(await _post("/api/market/intraday",
                                {"market": market, "code": code}))
    except Exception as exc:
        return f"查询分时失败：{_hint(exc)}"


@mcp.tool()
async def market_trading_days(start_date: str, end_date: str) -> str:
    """查询交易日历。日期格式 YYYYMMDD。"""
    try:
        return _fmt(await _post("/api/market/trading-days",
                                {"start_date": start_date, "end_date": end_date}))
    except Exception as exc:
        return f"查询交易日历失败：{_hint(exc)}"


@mcp.tool()
async def market_search_symbols(pattern: str, need_market: str = "") -> str:
    """搜索证券。pattern 为名称或代码片段；need_market 省略时不限定市场。"""
    try:
        payload: dict[str, Any] = {"pattern": pattern}
        if need_market:
            payload["need_market"] = need_market
        return _fmt(await _post("/api/market/search-symbols", payload))
    except Exception as exc:
        return f"搜索证券失败：{_hint(exc)}"


@mcp.tool()
async def market_complete_code(code: str = "", codes: list[str] | None = None) -> str:
    """证券代码补全。传 code 补全单个，传 codes 批量补全。"""
    try:
        payload: dict[str, Any] = {}
        if codes is not None:
            payload["codes"] = codes
        else:
            payload["code"] = code
        return _fmt(await _post("/api/market/complete-code", payload))
    except Exception as exc:
        return f"代码补全失败：{_hint(exc)}"


@mcp.tool()
async def market_stock_cn(limit: int = 50, offset: int = 0) -> str:
    """沪深证券目录。limit 默认 50，offset 默认 0。"""
    try:
        return _fmt(await _post("/api/market/stock-cn",
                                {"limit": limit, "offset": offset}))
    except Exception as exc:
        return f"查询证券目录失败：{_hint(exc)}"


@mcp.tool()
async def market_login(username: str, password: str) -> str:
    """账号密码登录行情网关。"""
    try:
        return _fmt(await _post("/api/market/login",
                                {"username": username, "password": password}))
    except Exception as exc:
        return f"登录失败：{_hint(exc)}"


@mcp.tool()
async def market_cached_login(client_path: str) -> str:
    """本机快捷登录。client_path 为同花顺安装目录绝对路径。"""
    try:
        return _fmt(await _post("/api/market/cached-login",
                                {"client_path": client_path}))
    except Exception as exc:
        return f"快捷登录失败：{_hint(exc)}"


@mcp.tool()
async def market_qr_begin() -> str:
    """App 扫码登录：获取二维码。返回 flow_id 与二维码 base64。"""
    try:
        return _fmt(await _post("/api/market/qr/begin", {}))
    except Exception as exc:
        return f"获取扫码二维码失败：{_hint(exc)}"


@mcp.tool()
async def market_qr_poll(flow_id: int) -> str:
    """App 扫码登录：轮询扫码状态。flow_id 由 market_qr_begin 返回。"""
    try:
        return _fmt(await _post("/api/market/qr/poll", {"flow_id": flow_id}))
    except Exception as exc:
        return f"查询扫码状态失败：{_hint(exc)}"


@mcp.tool()
async def market_logout() -> str:
    """退出行情登录。"""
    try:
        return _fmt(await _delete("/api/market/session"))
    except Exception as exc:
        return f"退出登录失败：{_hint(exc)}"


# --- 账户 -------------------------------------------------------------------

@mcp.tool()
async def account_balance() -> str:
    """查询资金账户（可用金额、总资产等）。"""
    try:
        return _fmt(await _get("/api/trader/balance"))
    except Exception as exc:
        return f"查询资金失败：{_hint(exc)}"


@mcp.tool()
async def account_position() -> str:
    """查询当前持仓。"""
    try:
        return _fmt(await _get("/api/trader/position"))
    except Exception as exc:
        return f"查询持仓失败：{_hint(exc)}"


@mcp.tool()
async def orders_active() -> str:
    """查询未成交委托（在飞委托）。"""
    try:
        return _fmt(await _get("/api/trader/orders-active"))
    except Exception as exc:
        return f"查询委托失败：{_hint(exc)}"


@mcp.tool()
async def orders_filled() -> str:
    """查询已成交委托（今日成交）。"""
    try:
        return _fmt(await _get("/api/trader/orders-filled"))
    except Exception as exc:
        return f"查询已成交委托失败：{_hint(exc)}"


@mcp.tool()
async def settlement(date_range: str = "") -> str:
    """查询结算单。date_range 格式如 '2026-01-01,2026-01-31'，留空查今日。"""
    try:
        return _fmt(await _get("/api/trader/settlement",
                               {"date_range": date_range} if date_range else None))
    except Exception as exc:
        return f"查询结算单失败：{_hint(exc)}"


@mcp.tool()
async def watchlist() -> str:
    """查询自选股列表。"""
    try:
        return _fmt(await _get("/api/trader/watchlist"))
    except Exception as exc:
        return f"查询自选股失败：{_hint(exc)}"


@mcp.tool()
async def accounts() -> str:
    """查询受控端可用资金账号列表（多账户场景）。"""
    try:
        return _fmt(await _get("/api/trader/accounts"))
    except Exception as exc:
        return f"查询账号列表失败：{_hint(exc)}"


@mcp.tool()
async def query_order(client_order_id: str | None = None,
                      entrust_no: str | None = None,
                      device_id: str | None = None) -> str:
    """按委托 id 或合同编号查单。至少给一个，优先 client_order_id。

    用于 submitted_unconfirmed 场景：调本工具核实委托真实状态，再决定重发还是撤单。
    """
    if not client_order_id and not entrust_no:
        return "client_order_id 与 entrust_no 至少给一个"
    try:
        return _fmt(await _post("/api/trader/query-order", {
            "client_order_id": client_order_id, "entrust_no": entrust_no,
            "device_id": device_id}))
    except Exception as exc:
        return f"查单失败：{_hint(exc)}"


@mcp.tool()
async def switch_account(slot: int, device_id: str | None = None) -> str:
    """切换当前操作的资金账号。slot 为账号序号（从 1 开始）。"""
    try:
        return _fmt(await _post("/api/trader/switch-account", {
            "slot": slot, "device_id": device_id}))
    except Exception as exc:
        return f"切换账号失败：{_hint(exc)}"


@mcp.tool()
async def trader_tools() -> str:
    """查询受控端支持的工具/方法清单（tools/list）。用于排查受控端能力差异。"""
    try:
        return _fmt(await _get("/api/trader/tools"))
    except Exception as exc:
        return f"查询工具清单失败：{_hint(exc)}"


# --- 交易（强制过风控闸门） ---------------------------------------------------

@mcp.tool()
async def place_order(side: str, stock_no: str, amount: int,
                      price: float | None = None,
                      order_type: str = "LIMIT",
                      client_order_id: str | None = None,
                      device_id: str | None = None,
                      advice_id: str | None = None) -> str:
    """下单（买入/卖出）。会被风控闸门拦截（白名单、数量、金额、日内额度、dry_run）。

    side: buy 或 sell
    stock_no: 6 位证券代码
    amount: 股数，A 股必须为 100 的整数倍
    price: 限价；None 表示不指定（order_type=FIVE_LEVEL_IOC 时可用）
    order_type: LIMIT（限价）或 FIVE_LEVEL_IOC（五档即成即撤）
    client_order_id: 幂等委托 id（gl-{uuid7}）。**重发未确认委托时必须复用原 id**，
        留空则自动生成新 id（仅用于首次下单，不可用于重发）
    device_id: 指定受控端设备 id；多受控端时用，留空则选最近在线的
    advice_id: **关联建议 id（必填）**。不带 advice_id 的下单返回 need_confirmation——
        AI 对话不能绕开确认闭环。先调 advice_create 落库建议，用户确认后再带 advice_id 下单。

    重要：返回 submitted_unconfirmed 表示「结果不可知、可能已提交」，
    此时绝不可换新 id 重下，只能用同一 client_order_id 原样重发。
    """
    if side not in ("buy", "sell"):
        return "side 必须是 buy 或 sell"
    if not advice_id:
        return _fmt({"ok": False, "status": "failed",
                     "code": "need_confirmation",
                     "message": "AI 对话下单必须先创建建议（advice_create）并获用户确认，"
                                "再带 advice_id 调 place_order。这是确认闭环的协议约束。"})
    try:
        return _fmt(await _post("/api/order", {
            "side": side, "stock_no": stock_no, "amount": amount,
            "price": price, "order_type": order_type,
            "client_order_id": client_order_id, "device_id": device_id,
            "advice_id": advice_id}))
    except Exception as exc:
        return f"下单失败：{_hint(exc)}"


@mcp.tool()
async def cancel_order(entrust_no: str,
                       client_order_id: str | None = None,
                       device_id: str | None = None) -> str:
    """按合同编号（委托号）撤单。

    client_order_id: 撤单的幂等 id。**重撤必须复用原 id**，留空自动生成（仅首次）
    device_id: 指定受控端，留空选最近在线的
    """
    try:
        return _fmt(await _post("/api/order/cancel", {
            "entrust_no": entrust_no, "client_order_id": client_order_id,
            "device_id": device_id}))
    except Exception as exc:
        return f"撤单失败：{_hint(exc)}"


@mcp.tool()
async def confirm_external_cancel(confirmation_token: str,
                                  entrust_no: str | None = None,
                                  client_order_id: str | None = None,
                                  device_id: str | None = None) -> str:
    """两步确认撤单。当 cancel_order 返回 need_confirm 时，带上 confirmation_token 再调本工具。

    场景：本地 GUI 券商撤掉了一笔本工程未登记的委托，受控端要求二次确认才执行。
    """
    try:
        return _fmt(await _post("/api/order/confirm-external-cancel", {
            "confirmation_token": confirmation_token, "entrust_no": entrust_no,
            "client_order_id": client_order_id, "device_id": device_id}))
    except Exception as exc:
        return f"确认撤单失败：{_hint(exc)}"


# --- 回测 -------------------------------------------------------------------

@mcp.tool()
async def backtest(market: str, code: str, strategy: str = "sma_cross",
                   count: int = 500, cash: float = 1_000_000.0,
                   interval: str = "day", adjust: str = "forward",
                   commission: float = 0.0003,
                   params_json: str | None = None) -> str:
    """对单标的跑一次回测（backtrader，事件驱动，与实盘语义一致）。

    strategy: sma_cross（双均线）| buy_and_hold（买入持有）| rsi_reversal（RSI 反转）
              | kdj_reversal（KDJ 的 J 值反转）
    interval: day / 1m / 5m
    adjust: ""=不复权 / forward=前复权 / backward=后复权
    commission: 单边手续费率，默认 0.0003（万三）
    params_json: 策略参数的 JSON 字符串，如 '{"fast":10,"slow":30}'；留空用策略默认值
    返回收益、最大回撤、胜率与净值曲线。
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/backtest", {
            "market": market, "code": code, "strategy": strategy,
            "count": count, "cash": cash, "interval": interval,
            "adjust": adjust, "commission": commission, "params": params}))
    except Exception as exc:
        return f"回测失败：{_hint(exc)}"


# --- 因子研究（只读计算，不落库）---------------------------------------------

@mcp.tool()
async def factor_list() -> str:
    """列出内置因子清单与参数说明（momentum/reversal/volatility/volume_ratio 等）。"""
    try:
        return _fmt(await _get("/api/factor/factors"))
    except Exception as exc:
        return f"查询因子清单失败：{_hint(exc)}"


@mcp.tool()
async def factor_ic(code: str, market: str = "USHA", factor: str = "momentum",
                    count: int = 500, interval: str = "day",
                    adjust: str = "forward", horizon: int = 5,
                    params_json: str | None = None) -> str:
    """单因子 IC / IR 分析（因子值与未来 horizon 根收益的秩相关）。

    code: 6 位证券代码
    market: 沪A=USHA，深A=USZA
    factor: 内置因子名，先调 factor_list 查看清单
    count: 取 K 线根数，默认 500
    interval: day / 1m / 5m
    adjust: ""=不复权，forward=前复权，backward=后复权
    horizon: 预测未来收益的根数，默认 5
    params_json: 因子自身参数 JSON，如 '{"window":20}'；留空用因子默认参数
    只读纯计算，不落库。
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/factor/ic", {
            "market": market, "code": code, "factor": factor,
            "count": count, "interval": interval, "adjust": adjust,
            "horizon": horizon, "params": params}))
    except Exception as exc:
        return f"因子 IC 分析失败：{_hint(exc)}"


@mcp.tool()
async def factor_layered(code: str, market: str = "USHA", factor: str = "momentum",
                         count: int = 500, interval: str = "day",
                         adjust: str = "forward", horizon: int = 5,
                         layers: int = 5,
                         params_json: str | None = None) -> str:
    """单因子分层回测：按因子值分 layers 组，看各组未来收益是否单调。

    code: 6 位证券代码
    market: 沪A=USHA，深A=USZA
    factor: 内置因子名
    horizon: 预测未来收益的根数，默认 5
    layers: 分层组数，默认 5
    params_json: 因子自身参数 JSON，如 '{"window":20}'；留空用因子默认参数
    只读纯计算，不落库。
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/factor/layered", {
            "market": market, "code": code, "factor": factor,
            "count": count, "interval": interval, "adjust": adjust,
            "horizon": horizon, "layers": layers, "params": params}))
    except Exception as exc:
        return f"因子分层回测失败：{_hint(exc)}"


@mcp.tool()
async def factor_oos(code: str, market: str = "USHA", factor: str = "momentum",
                     count: int = 500, interval: str = "day",
                     adjust: str = "forward", horizon: int = 5,
                     oos_window: int = 40, oos_step: int = 20,
                     params_json: str | None = None) -> str:
    """单因子滚动样本外检验（滚动窗口内算 IC，看因子是否稳定）。

    code: 6 位证券代码
    market: 沪A=USHA，深A=USZA
    factor: 内置因子名
    horizon: 预测未来收益的根数，默认 5
    oos_window: 滚动窗口根数，默认 40
    oos_step: 滚动步长根数，默认 20
    params_json: 因子自身参数 JSON，如 '{"window":20}'；留空用因子默认参数
    只读纯计算，不落库。
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/factor/oos", {
            "market": market, "code": code, "factor": factor,
            "count": count, "interval": interval, "adjust": adjust,
            "horizon": horizon, "oos_window": oos_window,
            "oos_step": oos_step, "params": params}))
    except Exception as exc:
        return f"因子滚动样本外检验失败：{_hint(exc)}"


@mcp.tool()
async def factor_report(code: str, market: str = "USHA", factor: str = "momentum",
                        count: int = 500, interval: str = "day",
                        adjust: str = "forward", horizon: int = 5,
                        layers: int = 5, oos_window: int = 40,
                        oos_step: int = 20,
                        params_json: str | None = None) -> str:
    """单因子一页式报告：IC + 分层 + 滚动 OOS 合并。

    任一项失败只在自己那项带 error 字段，不清空整份报告。
    code: 6 位证券代码
    market: 沪A=USHA，深A=USZA
    factor: 内置因子名
    horizon: 预测未来收益的根数，默认 5
    layers: 分层组数，默认 5
    oos_window: 滚动窗口根数，默认 40
    oos_step: 滚动步长根数，默认 20
    params_json: 因子自身参数 JSON，如 '{"window":20}'；留空用因子默认参数
    只读纯计算，不落库。
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/factor/report", {
            "market": market, "code": code, "factor": factor,
            "count": count, "interval": interval, "adjust": adjust,
            "horizon": horizon, "layers": layers,
            "oos_window": oos_window, "oos_step": oos_step, "params": params}))
    except Exception as exc:
        return f"因子报告生成失败：{_hint(exc)}"


@mcp.tool()
async def factor_compare(code: str, market: str = "USHA",
                         factors: list[str] | None = None,
                         count: int = 500, interval: str = "day",
                         adjust: str = "forward", horizon: int = 5,
                         layers: int = 5, oos_window: int = 40,
                         oos_step: int = 20,
                         params_json: str | None = None) -> str:
    """同一标的多因子横向对比：IC、滚动 IC 均值/IR、分层单调与分位收益差。

    factors 留空对比全部内置因子；按输入顺序返回，不排序、不标最优。
    单个因子未知或算不出只在该行带 errors，不影响其他因子。
    code: 6 位证券代码
    market: 沪A=USHA，深A=USZA
    factors: 因子名列表，如 ["momentum","reversal"]；留空=全部内置因子
    horizon: 预测未来收益的根数，默认 5
    layers: 分层组数，默认 5
    oos_window: 滚动窗口根数，默认 40
    oos_step: 滚动步长根数，默认 20
    params_json: 因子自身参数 JSON，如 '{"window":20}'；留空用因子默认参数
    只读纯计算，不落库、不撮合、不下单。
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/factor/compare", {
            "market": market, "code": code, "factors": factors or [],
            "count": count, "interval": interval, "adjust": adjust,
            "horizon": horizon, "layers": layers,
            "oos_window": oos_window, "oos_step": oos_step, "params": params}))
    except Exception as exc:
        return f"多因子对比失败：{_hint(exc)}"


@mcp.tool()
async def factor_cross_section_ic(codes: list[str], market: str = "USHA",
                                  factor: str = "momentum", count: int = 500,
                                  interval: str = "day", adjust: str = "forward",
                                  horizon: int = 5,
                                  params_json: str | None = None) -> str:
    """多标的横截面 IC：每期按因子值排序，算与未来收益的截面秩相关。

    codes: 证券代码列表（至少 5 只才有横截面意义），如 ["600000","600001",...]
    market: 沪A=USHA，深A=USZA
    factor: 内置因子名
    horizon: 预测未来收益的根数，默认 5
    params_json: 因子自身参数 JSON，如 '{"window":20}'；留空用因子默认参数
    取数失败的标的会列在 failures 中，不静默丢弃。只读纯计算，不落库。
    """
    if not codes:
        return "codes 不能为空：横截面检验需要至少 5 只标的的代码列表"
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/factor/cross-section/ic", {
            "market": market, "codes": codes, "factor": factor,
            "count": count, "interval": interval, "adjust": adjust,
            "horizon": horizon, "params": params}))
    except Exception as exc:
        return f"横截面 IC 分析失败：{_hint(exc)}"


@mcp.tool()
async def factor_cross_section_report(codes: list[str], market: str = "USHA",
                                      factor: str = "momentum", count: int = 500,
                                      interval: str = "day", adjust: str = "forward",
                                      horizon: int = 5, layers: int = 5,
                                      params_json: str | None = None) -> str:
    """多标的横截面一页式报告：横截面 IC + 分层，各自独立带 error。

    codes: 证券代码列表（至少 5 只才有横截面意义），如 ["600000","600001",...]
    market: 沪A=USHA，深A=USZA
    factor: 内置因子名
    horizon: 预测未来收益的根数，默认 5
    layers: 分层组数，默认 5
    params_json: 因子自身参数 JSON，如 '{"window":20}'；留空用因子默认参数
    取数失败的标的会列在 failures 中，不静默丢弃。只读纯计算，不落库。
    """
    if not codes:
        return "codes 不能为空：横截面检验需要至少 5 只标的的代码列表"
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/factor/cross-section/report", {
            "market": market, "codes": codes, "factor": factor,
            "count": count, "interval": interval, "adjust": adjust,
            "horizon": horizon, "layers": layers, "params": params}))
    except Exception as exc:
        return f"横截面报告生成失败：{_hint(exc)}"


# --- 建议台账（方案 4.2）---------------------------------------------------

@mcp.tool()
async def advice_create(symbol: str, side: str, qty: int,
                        market: str = "USHA",
                        price_ref: float | None = None,
                        stop_loss: float | None = None,
                        position_pct: float | None = None,
                        thesis: str = "",
                        confidence: str = "medium",
                        evidence_json: str | None = None) -> str:
    """落库一条交易建议，返回 advice_id。

    side: buy / sell
    qty: 股数（100 整数倍）
    stop_loss: 止损位（买入必填）
    thesis: 建议理由
    confidence: high / medium / low
    evidence_json: 证据链 JSON 字符串。**每个数字都要带来源与时间**，否则客户端不展示它。
        推荐结构：
        - '{"quote": {"price": 1700.0, "time": "2026-11-09T09:30:00"}}'
        - '{"backtest": {"strategy": "sma_cross", "period": "2024-01~2025-06", "samples": 240, "return": 12.4}}'
        - '{"signal": {"strategy_id": "st-xxx", "bar_time": "2026-11-09T14:55", "action": "buy"}}'
        只写裸数字（如 '{"backtest_return": 12.4}'）会被判为"无法核对来路"而不展示。

    落库后状态为 proposed，等待用户 decide。这是信任阶梯与复盘闭环的数据基础。
    """
    if side not in ("buy", "sell"):
        return "side 必须是 buy 或 sell"
    evidence: dict[str, Any] = {}
    if evidence_json:
        try:
            parsed = json.loads(evidence_json)
            if isinstance(parsed, dict):
                evidence = parsed
        except ValueError:
            return f"evidence_json 不是合法 JSON：{evidence_json}"
    try:
        return _fmt(await _post("/api/advice", {
            "symbol": symbol, "side": side, "qty": qty, "market": market,
            "price_ref": price_ref, "stop_loss": stop_loss,
            "position_pct": position_pct, "thesis": thesis,
            "confidence": confidence, "evidence": evidence, "source": "octop"}))
    except Exception as exc:
        return f"创建建议失败：{_hint(exc)}"


@mcp.tool()
async def advice_list(status: str | None = None,
                      date: str | None = None,
                      symbol: str | None = None) -> str:
    """查建议台账。可按 status（proposed/accepted/rejected/executed/expired）、date、symbol 过滤。

    返回建议列表与结算结果（若有）。用于复盘与信任阶梯数据源。
    """
    params: dict[str, Any] = {}
    if status:
        params["status"] = status
    if date:
        params["date"] = date
    if symbol:
        params["symbol"] = symbol
    try:
        return _fmt(await _get("/api/advice", params or None))
    except Exception as exc:
        return f"查询建议失败：{_hint(exc)}"


@mcp.tool()
async def advice_decide(advice_id: str, decision: str,
                        order_client_id: str | None = None) -> str:
    """对建议做用户决策：accept 或 reject。

    decision: accept / reject
    order_client_id: accept 时关联的委托 id（执行后用于结算追踪）

    只能从 proposed 状态决策。accepted 后由 execution-trader 下单并标记 executed。
    """
    if decision not in ("accept", "reject"):
        return "decision 必须是 accept 或 reject"
    try:
        return _fmt(await _post(f"/api/advice/{advice_id}/decide", {
            "decision": decision, "order_client_id": order_client_id}))
    except Exception as exc:
        return f"决策失败：{_hint(exc)}"


@mcp.tool()
async def advice_stats(period: str = "week") -> str:
    """建议统计：胜率、采纳率、结算数。period: week / month。

    用于周报复盘与信任阶梯解锁条件评估。
    """
    try:
        return _fmt(await _get("/api/advice/stats", {"period": period}))
    except Exception as exc:
        return f"统计失败：{_hint(exc)}"


# --- 监控规则（方案 4.1）---------------------------------------------------

@mcp.tool()
async def alert_rules_list() -> str:
    """查看当前所有监控规则。"""
    try:
        return _fmt(await _get("/api/alerts/rules"))
    except Exception as exc:
        return f"查询规则失败：{_hint(exc)}"


@mcp.tool()
async def alert_rules_set(rule_id: str, rule_type: str, target: str = "",
                          params_json: str | None = None,
                          cooldown_secs: int = 1800,
                          daily_limit: int = 3,
                          level: str = "P1",
                          enabled: bool = True) -> str:
    """添加或更新监控规则。

    rule_type: stop_loss_hit / price_drop_pct / price_breakout /
               position_concentration / system_degraded / risk_cap_usage
    target: 标的代码（system_degraded 可空）
    params_json: 规则参数 JSON，如 '{"pct": 3.0, "window": "intraday"}'
    level: P0（立即打断）/ P1（正常推送）/ P2（汇总进简报）
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            parsed = json.loads(params_json)
            if isinstance(parsed, dict):
                params = parsed
        except ValueError:
            return f"params_json 不是合法 JSON：{params_json}"
    try:
        return _fmt(await _post("/api/alerts/rules", {
            "id": rule_id, "type": rule_type, "target": target,
            "params": params, "cooldown_secs": cooldown_secs,
            "daily_limit": daily_limit, "level": level,
            "channels": ["desk"], "enabled": enabled}))
    except Exception as exc:
        return f"设置规则失败：{_hint(exc)}"


# --- 记忆可视化（方案 4.4）-------------------------------------------------

@mcp.tool()
async def memory_list(category: str | None = None) -> str:
    """查看长期记忆。category: preference（偏好）/ lesson（复盘结论）/ incident（事故教训）。

    每条记忆都带来源（source + source_type），无来源的记忆不允许进入。
    incident 类只读不可删除。
    """
    try:
        return _fmt(await _get("/api/memory", {"category": category} if category else None))
    except Exception as exc:
        return f"查询记忆失败：{_hint(exc)}"


@mcp.tool()
async def memory_create(category: str, key: str, value: str,
                        source: str, source_type: str = "manual") -> str:
    """写入一条长期记忆。必须带来源。

    category: preference / lesson / incident
    key: 记忆键，如 risk_preference / stop_loss_rule
    value: 记忆值
    source: 来源标识（advice_id / review 日期 / incident 描述）
    source_type: advice / review / incident / manual
    """
    try:
        return _fmt(await _post("/api/memory", {
            "category": category, "key": key, "value": value,
            "source": source, "source_type": source_type}))
    except Exception as exc:
        return f"写入记忆失败：{_hint(exc)}"


@mcp.tool()
async def memory_delete(memory_id: str) -> str:
    """删除记忆。incident 类不可删除（事故教训永久留痕）。"""
    try:
        async with httpx.AsyncClient(base_url=API_BASE, timeout=_TIMEOUT) as c:
            resp = await c.delete(f"/api/memory/{memory_id}")
        if resp.status_code >= 400:
            return f"HTTP {resp.status_code}: {resp.text[:300]}"
        return _fmt(resp.json())
    except Exception as exc:
        return f"删除记忆失败：{_hint(exc)}"


# --- 信任阶梯（方案 3.2 / 4.6）---------------------------------------------

@mcp.tool()
async def trust_status() -> str:
    """查看当前信任等级、进度与护栏指标。

    返回当前等级（L1-L4）、距离下一等级的差距（天数@天数/胜率/样本）、护栏指标、升级阻碍。
    升级不由用户拍脑袋授权，而由 agent 用数据挣来。
    """
    try:
        return _fmt(await _get("/api/trust"))
    except Exception as exc:
        return f"查询信任状态失败：{_hint(exc)}"


# --- 策略产品线（方案 4.5）-------------------------------------------------

@mcp.tool()
async def strategy_create(name: str, code: str, explanation: str,
                          description: str = "",
                          params_json: str | None = None,
                          tags_json: str | None = None) -> str:
    """创建策略（AI 生成策略的落地点）。

    code: 策略 Python 代码（经沙箱校验：导入白名单+无危险调用+无未来函数）
    explanation: **必填**——这条策略在赌什么（强制解释）
    params_json: 策略参数 JSON，如 '{"fast":10,"slow":30}'
    tags_json: 标签 JSON，如 '["trend","ma"]'

    硬性约束：沙箱校验不通过或无 explanation 时拒绝创建。
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            params = json.loads(params_json)
        except ValueError:
            return "params_json 不是合法 JSON"
    tags: list = []
    if tags_json:
        try:
            tags = json.loads(tags_json)
        except ValueError:
            return "tags_json 不是合法 JSON"
    try:
        return _fmt(await _post("/api/strategy", {
            "name": name, "code": code, "explanation": explanation,
            "description": description, "params": params, "tags": tags,
            "source": "octop"}))
    except Exception as exc:
        return f"创建策略失败：{_hint(exc)}"


@mcp.tool()
async def strategy_list(status: str | None = None) -> str:
    """查看我的策略库。status: draft/verified/simulating/live/stopped。"""
    try:
        return _fmt(await _get("/api/strategy", {"status": status} if status else None))
    except Exception as exc:
        return f"查询策略失败：{_hint(exc)}"


@mcp.tool()
async def strategy_transition(strategy_id: str, new_status: str) -> str:
    """策略状态流转。new_status: draft/verified/simulating/live/stopped。

    合法转移：draft→verified→simulating→live→stopped（stopped→draft 回滚）。
    """
    try:
        return _fmt(await _post(f"/api/strategy/{strategy_id}/transition",
                                {"status": new_status}))
    except Exception as exc:
        return f"状态流转失败：{_hint(exc)}"


@mcp.tool()
async def strategy_templates() -> str:
    """列出内置策略模板（双均线/RSI反转/布林带突破/MACD金叉）及参数说明。

    用 strategy_generate 的 template 模式填充参数即可生成策略代码。
    """
    try:
        return _fmt(await _get("/api/strategy/templates"))
    except Exception as exc:
        return f"查询模板失败：{_hint(exc)}"


@mcp.tool()
async def strategy_generate(name: str, mode: str = "template",
                            template: str | None = None,
                            params_json: str | None = None,
                            code: str | None = None,
                            explanation: str = "",
                            backtest_code: str = "600000",
                            backtest_count: int = 500) -> str:
    """AI 生成策略：模板填充或自由代码，自动沙箱校验+回测+保存。

    mode=template：用内置模板 + params 生成代码（推荐，质量可控）
    mode=free：直接传入 AI 生成的 code（需自行保证通过沙箱校验）

    硬性约束：
    - 沙箱校验不通过 → 返回错误，不保存
    - 自动回测（用 backtest_code 标的），回测结果存入策略记录
    - 返回策略详情 + 沙箱结果 + 回测指标
    """
    params: dict[str, Any] = {}
    if params_json:
        try:
            params = json.loads(params_json)
        except ValueError:
            return "params_json 不是合法 JSON"
    payload = {
        "mode": mode, "name": name, "template": template,
        "params": params, "code": code, "explanation": explanation,
        "backtest_code": backtest_code, "backtest_count": backtest_count,
        "source": "octop",
    }
    try:
        return _fmt(await _post("/api/strategy/generate", payload))
    except Exception as exc:
        return f"生成策略失败：{_hint(exc)}"


@mcp.tool()
async def strategy_detail(strategy_id: str) -> str:
    """查看策略详情：代码、版本历史、回测记录。"""
    try:
        return _fmt(await _get(f"/api/strategy/{strategy_id}"))
    except Exception as exc:
        return f"查询策略详情失败：{_hint(exc)}"


@mcp.tool()
async def strategy_decay_status(strategy_id: str) -> str:
    """查看策略衰减监控状态（方案 4.8）。

    返回 5 项指标（胜率/回撤/夏普/连亏/信号量）和整体等级（green/yellow/orange/red）。
    orange 自动暂停，red 自动停用。**不可关闭**，只能调阈值。
    """
    try:
        return _fmt(await _get(f"/api/strategy/{strategy_id}/decay"))
    except Exception as exc:
        return f"查询衰减状态失败：{_hint(exc)}"


# --- 策略广场（方案 4.5.3）-------------------------------------------------

@mcp.tool()
async def plaza_list(source: str | None = None, tag: str | None = None) -> str:
    """策略广场：浏览共享策略代码。只共享代码，不做收益排行。

    source: official（官方模板）/ community（社区）
    tag: 标签过滤，如 trend / mean_reversion
    """
    params: dict[str, Any] = {}
    if source:
        params["source"] = source
    if tag:
        params["tag"] = tag
    try:
        return _fmt(await _get("/api/strategy-plaza", params or None))
    except Exception as exc:
        return f"查询广场失败：{_hint(exc)}"


@mcp.tool()
async def plaza_import(plaza_id: str) -> str:
    """导入广场策略到"我的策略"（复制，与原作者解耦）。

    导入时重新跑沙箱校验，通过后保存为 draft。返回 strategy_id 供后续回测/上线。
    """
    try:
        return _fmt(await _post(f"/api/strategy-plaza/{plaza_id}/import", {}))
    except Exception as exc:
        return f"导入策略失败：{_hint(exc)}"


# --- 多账户管理（方案 4.9）-------------------------------------------------

@mcp.tool()
async def accounts_managed_list() -> str:
    """多账户管理：查看已登记的账户列表与当前账户。

    与 accounts()（查询受控端物理账号）不同，本工具返回的是 QuantDesk 侧
    登记的账户配置（slot 对应 guling-trader 账号序号）。
    """
    try:
        return _fmt(await _get("/api/accounts"))
    except Exception as exc:
        return f"查询账户列表失败：{_hint(exc)}"


@mcp.tool()
async def account_switch_safe(slot: int) -> str:
    """安全切换账户（方案 4.9）。

    切换前自动检查：在飞委托必须为空 + 待确认建议必须为空。
    不满足时返回 409 并说明原因，避免换账户后丢失上下文。
    """
    try:
        return _fmt(await _post(f"/api/accounts/{slot}/switch", {}))
    except Exception as exc:
        return f"切换账户失败：{_hint(exc)}"


# --- 策略资金分配（方案 4.5.7）---------------------------------------------

@mcp.tool()
async def allocation_summary() -> str:
    """资金分配总览：总资金、默认分配方法、各策略的分配与可用额度。"""
    try:
        return _fmt(await _get("/api/allocation"))
    except Exception as exc:
        return f"查询分配总览失败：{_hint(exc)}"


@mcp.tool()
async def allocation_get(strategy_id: str) -> str:
    """查看单个策略的资金分配配置与可用额度。"""
    try:
        return _fmt(await _get(f"/api/strategy/{strategy_id}/allocation"))
    except Exception as exc:
        return f"查询分配配置失败：{_hint(exc)}"


@mcp.tool()
async def allocation_set(strategy_id: str, method: str = "equal",
                         fixed_capital: float = 0.0,
                         weight: float = 1.0) -> str:
    """设置策略资金分配。

    method: equal（等权）/ sharpe（按夏普加权）/ risk_parity（风险平价）/ fixed（固定上限）
    fixed_capital: fixed 模式下的固定资金上限
    weight: 权重（equal/sharpe/risk_parity 用）
    """
    if method not in ("equal", "sharpe", "risk_parity", "fixed"):
        return "method 必须是 equal/sharpe/risk_parity/fixed"
    try:
        async with httpx.AsyncClient(base_url=API_BASE, timeout=_TIMEOUT) as c:
            resp = await c.put(f"/api/strategy/{strategy_id}/allocation", json={
                "method": method, "fixed_capital": fixed_capital,
                "weight": weight})
        if resp.status_code >= 400:
            return f"HTTP {resp.status_code}: {resp.text[:300]}"
        return _fmt(resp.json())
    except Exception as exc:
        return f"设置分配失败：{_hint(exc)}"


# --- 紧急处置（方案 4.7）---------------------------------------------------

@mcp.tool()
async def emergency_all_stop() -> str:
    """一键全停：停止所有策略产生新信号。不撤已有委托。有 30 秒冷却。"""
    try:
        return _fmt(await _post("/api/emergency/all-stop"))
    except Exception as exc:
        return f"一键全停失败：{_hint(exc)}"


@mcp.tool()
async def emergency_all_close() -> str:
    """一键全平：对所有持仓发卖出委托。不保证全部成交（涨跌停可能卖不出）。"""
    try:
        return _fmt(await _post("/api/emergency/all-close"))
    except Exception as exc:
        return f"一键全平失败：{_hint(exc)}"


@mcp.tool()
async def emergency_cancel_all() -> str:
    """紧急撤单：撤销所有未成交委托。"""
    try:
        return _fmt(await _post("/api/emergency/cancel"))
    except Exception as exc:
        return f"紧急撤单失败：{_hint(exc)}"


@mcp.tool()
async def emergency_tighten_risk() -> str:
    """风控一键收紧：将单笔上限/日内额度降至 0，等效禁止新开仓。"""
    try:
        return _fmt(await _post("/api/emergency/tighten"))
    except Exception as exc:
        return f"风控收紧失败：{_hint(exc)}"


def main() -> None:
    """Octop 通过 stdio 拉起本服务。"""
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logger.info("QuantDesk MCP Server 启动，后端 API=%s", API_BASE)
    mcp.run()


if __name__ == "__main__":
    main()
