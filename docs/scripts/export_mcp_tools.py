"""从源码 AST 导出 MCP 工具清单（纯标准库，不导入 quant_desk，不联网）。

单一事实源：quant-desk/src/quant_desk/mcp_server.py
    - 工具名 = 带 ``@mcp.tool()`` 装饰器的函数名
    - 参数 = 函数签名（含默认值）
    - 用途 = docstring 第一行
    - 调用 = 函数体内 ``_get/_post/_delete`` 或 ``httpx`` 的直接调用路径
    - 性质 = 根据上述调用 + 源码 docstring/实现的只读/会话/写入语义判定

用法（仓库根目录执行）::

    python docs/scripts/export_mcp_tools.py
    python docs/scripts/export_mcp_tools.py --format json

文档 docs/mcp-tools.md 里的工具数量与表格由本脚本核对；源码变更后请重跑。
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER = REPO_ROOT / "quant-desk" / "src" / "quant_desk" / "mcp_server.py"

# 以下集合来自逐条阅读 mcp_server.py：这些 POST 只做查询/计算，不落库、不改会话、不发单。
READONLY_POST = {
    "market_quote", "market_klines", "market_trading_status", "market_depth",
    "market_tick", "market_corporate_action", "market_intraday", "market_trading_days",
    "market_search_symbols", "market_complete_code", "market_stock_cn",
    "query_order", "backtest", "advice_list", "advice_stats",
    "alert_rules_list", "memory_list", "trust_status", "strategy_list",
    "strategy_templates", "strategy_detail", "strategy_decay_status",
    "plaza_list", "accounts_managed_list", "allocation_summary", "allocation_get",
    # 因子研究：全部为纯计算（不落库、不撮合、不改会话），POST 仅用于传参数
    "factor_ic", "factor_layered", "factor_oos", "factor_report",
    "factor_compare", "factor_cross_section_ic", "factor_cross_section_report",
}
# 会话操作：改变行情网关登录态，但不属于查询，也不属于交易写库。
SESSION_TOOLS = {
    "market_login", "market_cached_login", "market_qr_begin",
    "market_qr_poll", "market_logout",
}
# 分组按源码中的注释分节（# --- xxx ---）。
GROUPS = [
    ("系统", ["desk_status", "risk_status"]),
    ("行情", ["market_quote", "market_klines", "market_trading_status", "market_depth",
              "market_tick", "market_corporate_action", "market_intraday",
              "market_trading_days", "market_search_symbols", "market_complete_code",
              "market_stock_cn"]),
    ("行情会话", ["market_login", "market_cached_login", "market_qr_begin",
                  "market_qr_poll", "market_logout"]),
    ("账户与委托", ["account_balance", "account_position", "orders_active", "orders_filled",
                    "settlement", "watchlist", "accounts", "query_order",
                    "switch_account", "trader_tools"]),
    ("交易", ["place_order", "cancel_order", "confirm_external_cancel"]),
    ("回测", ["backtest"]),
    ("建议台账", ["advice_create", "advice_list", "advice_decide", "advice_stats"]),
    ("监控规则", ["alert_rules_list", "alert_rules_set"]),
    ("记忆", ["memory_list", "memory_create", "memory_delete"]),
    ("信任阶梯", ["trust_status"]),
    ("策略", ["strategy_create", "strategy_list", "strategy_transition",
              "strategy_templates", "strategy_generate", "strategy_detail",
              "strategy_decay_status"]),
    ("策略广场", ["plaza_list", "plaza_import"]),
    ("多账户管理", ["accounts_managed_list", "account_switch_safe"]),
    ("资金分配", ["allocation_summary", "allocation_get", "allocation_set"]),
    ("紧急处置", ["emergency_all_stop", "emergency_all_close",
                  "emergency_cancel_all", "emergency_tighten_risk"]),
    ("因子研究", ["factor_list", "factor_ic", "factor_layered", "factor_oos",
                  "factor_report", "factor_compare",
                  "factor_cross_section_ic", "factor_cross_section_report"]),
]


def _unwrap_default(node: ast.expr) -> str:
    try:
        return repr(ast.literal_eval(node))
    except (ValueError, TypeError):
        return ast.unparse(node)


def _params(fn: ast.AsyncFunctionDef | ast.FunctionDef) -> list[str]:
    args = fn.args
    out: list[str] = []
    positional = list(args.posonlyargs) + list(args.args)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    for arg, default in zip(positional, defaults):
        ann = ast.unparse(arg.annotation) if arg.annotation else "Any"
        out.append(f"{arg.arg}: {ann}" +
                   (f" = {_unwrap_default(default)}" if default is not None else ""))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        ann = ast.unparse(arg.annotation) if arg.annotation else "Any"
        out.append(f"{arg.arg}: {ann}" +
                   (f" = {_unwrap_default(default)}" if default is not None else ""))
    if args.vararg:
        out.append(f"*{args.vararg.arg}")
    if args.kwarg:
        out.append(f"**{args.kwarg.arg}")
    return out


def _first_doc_line(fn: ast.AsyncFunctionDef | ast.FunctionDef) -> str:
    doc = ast.get_docstring(fn) or ""
    for line in doc.splitlines():
        line = line.strip()
        if line:
            return line.rstrip("。")
    return "（源码无 docstring）"


def _call_info(fn: ast.AsyncFunctionDef | ast.FunctionDef) -> tuple[str, str]:
    """返回 (HTTP 方法, 路径)；路径含 f-string 时用 {param} 占位。"""
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else (
            func.id if isinstance(func, ast.Name) else "")
        if name in ("_get", "_post", "_delete", "put", "get", "post", "delete"):
            if node.args:
                path_node = node.args[0]
                try:
                    path = str(ast.literal_eval(path_node))
                except (ValueError, TypeError):
                    path = ast.unparse(path_node).replace("f", "", 1).strip("'\"")
                    # f"/api/x/{sid}" -> /api/x/{sid}
                method = {"_get": "GET", "_post": "POST", "_delete": "DELETE",
                          "get": "GET", "post": "POST", "delete": "DELETE",
                          "put": "PUT"}[name]
                return method, path
    return "?", "?"


def _nature(name: str, method: str) -> str:
    if name in SESSION_TOOLS:
        return "会话"
    if method in ("GET", "?"):
        return "只读"
    if method == "POST" and name in READONLY_POST:
        return "只读"
    return "写"


def export() -> list[dict[str, Any]]:
    tree = ast.parse(SERVER.read_text(encoding="utf-8"), filename=str(SERVER))
    tools: list[dict[str, Any]] = []
    for node in tree.body:
        if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        if not any(
            (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
             and d.func.attr == "tool")
            for d in node.decorator_list
        ):
            continue
        method, path = _call_info(node)
        tools.append({
            "name": node.name,
            "group": next((g for g, names in GROUPS for n in names if n == node.name), "未分组"),
            "params": _params(node),
            "purpose": _first_doc_line(node),
            "method": method,
            "path": path,
            "nature": _nature(node.name, method),
            "line": node.lineno,
        })
    return tools


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--format", choices=["md", "json"], default="md")
    args = ap.parse_args()
    tools = export()
    if args.format == "json":
        print(json.dumps(tools, ensure_ascii=False, indent=2))
    else:
        last_group = None
        for g, _ in GROUPS:
            rows = [t for t in tools if t["group"] == g]
            if not rows:
                continue
            if g != last_group:
                print(f"\n### {g}")
                last_group = g
            for t in rows:
                params = ", ".join(t["params"]) or "无"
                print(f"- `{t['name']}`（{t['nature']}，{t['method']} {t['path']}）"
                      f" — {t['purpose']}\n  参数：{params}")
    print(f"\n[mcp_server.py] @mcp.tool() 共 {len(tools)} 个；"
          f"未分组 {sum(1 for t in tools if t['group'] == '未分组')} 个", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
