"""QuantDesk 命令行入口。

子命令
------
- ``serve``  启动后端（内嵌 relay + 工作台 API）
- ``mcp``    以 MCP Server 启动（供 Octop 调用，stdio）
- ``query``  查询行情 / 持仓 / 委托 / 风控（调后端 REST）
- ``order``  下单 / 撤单（调后端 REST，强制过风控闸门）
- ``backtest`` 跑一次回测

query / order / backtest 都是后端 REST 的薄壳——不绕过风控，不直连 kkdate / kktrade 网关。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Any


def _default_api_base() -> str:
    """端口从 config 单一事实源读取，杜绝 8788/18788 漂移。"""
    from .config import get_settings
    return f"http://127.0.0.1:{get_settings().api.port}"


API_BASE = os.environ.get("QD_API_BASE", _default_api_base()).rstrip("/")


def _serve(host: str | None, port: int | None, reload: bool) -> None:
    import uvicorn

    from .api import create_app
    from .config import get_settings

    settings = get_settings()
    uvicorn.run(
        "quant_desk.api.app:app" if reload else create_app(),
        host=host or settings.api.host,
        port=port or settings.api.port,
        reload=reload,
        log_level="info",
    )


def _http_get(path: str, params: dict[str, Any] | None = None) -> Any:
    import httpx

    with httpx.Client(base_url=API_BASE, timeout=35) as c:
        resp = c.get(path, params=params)
    if resp.status_code >= 400:
        print(f"HTTP {resp.status_code}: {resp.text[:500]}", file=sys.stderr)
        sys.exit(1)
    return resp.json()


def _http_post(path: str, payload: dict[str, Any]) -> Any:
    import httpx

    with httpx.Client(base_url=API_BASE, timeout=35) as c:
        resp = c.post(path, json=payload)
    if resp.status_code >= 400:
        print(f"HTTP {resp.status_code}: {resp.text[:500]}", file=sys.stderr)
        sys.exit(1)
    return resp.json()


def _print(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def _cmd_query(args: argparse.Namespace) -> int:
    target = args.target
    if target == "health":
        _print(_http_get("/api/health"))
    elif target == "risk":
        _print(_http_get("/api/risk"))
    elif target == "balance":
        _print(_http_get("/api/trader/balance"))
    elif target == "position":
        _print(_http_get("/api/trader/position"))
    elif target == "orders":
        _print(_http_get("/api/trader/orders-active"))
    elif target == "filled":
        _print(_http_get("/api/trader/orders-filled"))
    elif target == "quote":
        sec = args.symbols
        _print(_http_post("/api/market/quote",
                          {"securities": sec, "market_group": args.market_group}))
    elif target == "klines":
        payload: dict[str, Any] = {"market": args.market, "code": args.code,
                                   "interval": args.interval, "adjust": args.adjust}
        if args.count:
            payload["count"] = args.count
        elif args.start and args.end:
            payload["start_date"] = args.start
            payload["end_date"] = args.end
        else:
            payload["count"] = 120
        _print(_http_post("/api/market/klines", payload))
    else:
        print(f"未知查询目标：{target}", file=sys.stderr)
        return 1
    return 0


def _cmd_order(args: argparse.Namespace) -> int:
    if args.action == "cancel":
        _print(_http_post("/api/order/cancel",
                          {"entrust_no": args.entrust_no,
                           "client_order_id": args.client_order_id}))
        return 0

    payload: dict[str, Any] = {
        "side": args.action, "stock_no": args.stock_no, "amount": args.amount,
        "order_type": args.order_type, "client_order_id": args.client_order_id,
    }
    if args.advice_id:
        payload["advice_id"] = args.advice_id
    if args.price is not None:
        payload["price"] = args.price
    result = _http_post("/api/order", payload)
    _print(result)
    if isinstance(result, dict) and result.get("unconfirmed"):
        print("\n⚠ 结果不可知（可能已提交）。重发必须复用同一 client_order_id，切勿换新 id。",
              file=sys.stderr)
    return 0 if (isinstance(result, dict) and result.get("ok")) else 1


def _cmd_backtest(args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {
        "market": args.market, "code": args.code, "strategy": args.strategy,
        "count": args.count, "cash": args.cash,
        "interval": args.interval, "adjust": args.adjust,
        "commission": args.commission,
    }
    if args.params:
        try:
            payload["params"] = json.loads(args.params)
        except ValueError as exc:
            print(f"--params 不是合法 JSON：{exc}", file=sys.stderr)
            return 1
    _print(_http_post("/api/backtest", payload))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="quant-desk",
        description="QuantDesk：Octop(AI) + kkdate(行情) + kktrade(执行)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # serve
    serve_p = sub.add_parser("serve", help="启动后端（内嵌 relay + 工作台 API）")
    serve_p.add_argument("--host", default=None)
    serve_p.add_argument("--port", type=int, default=None)
    serve_p.add_argument("--reload", action="store_true")

    # mcp
    sub.add_parser("mcp", help="以 MCP Server 启动（供 Octop 调用，stdio）")

    # query
    q = sub.add_parser("query", help="查询行情/持仓/委托/风控（调后端 REST）")
    q.add_argument("target",
                   choices=["health", "risk", "balance", "position",
                            "orders", "filled", "quote", "klines"])
    q.add_argument("symbols", nargs="*", default=[], help="quote 时的证券代码列表")
    q.add_argument("--code", default="600000", help="klines 时的证券代码")
    q.add_argument("--market", default="USHA", help="市场码 USHA/USZA")
    q.add_argument("--market-group", default="cn", dest="market_group")
    q.add_argument("--count", type=int, default=0)
    q.add_argument("--start", default=None, help="klines 起始日期 YYYYMMDD")
    q.add_argument("--end", default=None, help="klines 结束日期 YYYYMMDD")
    q.add_argument("--interval", default="day")
    q.add_argument("--adjust", default="forward")

    # order
    o = sub.add_parser("order", help="下单/撤单（强制过风控闸门）")
    o.add_argument("action", choices=["buy", "sell", "cancel"])
    o.add_argument("stock_no", nargs="?", help="证券代码（buy/sell 时必填）")
    o.add_argument("amount", nargs="?", type=int, help="股数（buy/sell 时必填）")
    o.add_argument("--price", type=float, default=None, help="限价")
    o.add_argument("--order-type", default="LIMIT", dest="order_type")
    o.add_argument("--client-order-id", default=None, dest="client_order_id",
                   help="幂等 id（重发时填原 id）")
    o.add_argument("--entrust-no", default=None, dest="entrust_no",
                   help="撤单的合同编号（cancel 时必填）")
    o.add_argument("--advice-id", default=None, dest="advice_id",
                   help="关联建议 id（buy/sell 必填；不带会被服务端拦下）")

    # backtest
    bt = sub.add_parser("backtest", help="跑一次回测")
    bt.add_argument("code", help="6 位证券代码")
    bt.add_argument("--market", default="USHA")
    bt.add_argument("--strategy", default="sma_cross")
    bt.add_argument("--count", type=int, default=500)
    bt.add_argument("--cash", type=float, default=1_000_000)
    bt.add_argument("--interval", default="day")
    bt.add_argument("--adjust", default="forward")
    bt.add_argument("--commission", type=float, default=0.0003)
    bt.add_argument("--params", default=None, help='策略参数 JSON，如 \'{"fast":10,"slow":30}\'')

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")

    if args.cmd == "serve":
        _serve(args.host, args.port, args.reload)
        return 0
    if args.cmd == "mcp":
        from .mcp_server import main as mcp_main
        mcp_main()
        return 0
    if args.cmd == "query":
        return _cmd_query(args)
    if args.cmd == "order":
        if args.action in ("buy", "sell") and (not args.stock_no or not args.amount):
            o.error("buy/sell 需要提供 stock_no 和 amount")
        if args.action == "cancel" and not args.entrust_no:
            o.error("cancel 需要提供 --entrust-no")
        return _cmd_order(args)
    if args.cmd == "backtest":
        return _cmd_backtest(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
