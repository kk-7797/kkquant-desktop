"""LLM 客户端层：让 AgentService 通过 OpenAI 兼容协议做 function-calling。

设计要点
--------
- 只走 ``/chat/completions``（非流式），DeepSeek / 通义 / 智谱 / Kimi / 自定义端点均兼容。
- ``LlmClient`` 与配置解耦：只吃一个 ``LlmConfig``，便于测试时注入 Fake。
- 工具契约（``AGENT_TOOL_SCHEMAS``）和 system prompt 放这里——它们是"给模型的接口定义"。
  **高风险工具（place_order / cancel_order / advice_decide / memory_delete 等）刻意不暴露**：
  模型只能产出建议卡片，真正的下单确认权始终在服务端确认闸门 + 用户手里。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from ..clients.llm import LlmClient, LlmCompletion, LlmError, ToolCallRequest

logger = logging.getLogger(__name__)

__all__ = [
    "LlmClient", "LlmCompletion", "ToolCallRequest", "LlmError",
    "AGENT_TOOL_NAMES", "AGENT_TOOL_SCHEMAS", "build_system_prompt",
]


# ---------------------------------------------------------------------------
# 工具契约：只读/分析/建议类（SKILL.md 的 A/B 级 + trade_advice），模型可自主编排；
# C 状态变更 / D 资金交易类一律不暴露——完整分级见 octop/skills/quant-desk/SKILL.md
# 「工具分级与权限边界」一节。执行层 _dispatch_llm_tool 再做一次 fail-closed 校验。
# ---------------------------------------------------------------------------
def _tool(name: str, description: str,
          properties: dict[str, Any] | None = None,
          required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties or {},
                "required": required or [],
            },
        },
    }


AGENT_TOOL_SCHEMAS: list[dict[str, Any]] = [
    _tool("desk_status", "查看系统状态：行情网关是否在线、受控端是否在线、风控是 dry_run 还是实盘。交易类操作前先调它。"),
    _tool("market_quote", "查询实时行情快照。securities 为证券代码列表，如 ['USHA600000']（沪A=USHA，深A=USZA）。",
          {"securities": {"type": "array", "items": {"type": "string"},
                          "description": "证券代码列表"}}, ["securities"]),
    _tool("market_klines", "查询历史 K 线。market: USHA(沪A)/USZA(深A)，code: 6 位代码，count: 根数。",
          {"market": {"type": "string"}, "code": {"type": "string"},
           "count": {"type": "integer", "default": 120}}, ["market", "code"]),
    _tool("account_balance", "查询当前可用资金与总资产。"),
    _tool("account_position", "查询当前持仓明细。"),
    _tool("orders_active", "查询未成交/在飞委托（核实 submitted_unconfirmed 用）。"),
    _tool("orders_filled", "查询今日已成交委托。"),
    _tool("watchlist", "查询自选股列表。"),
    _tool("backtest", "跑一次策略回测（双均线）。返回收益率、最大回撤、胜率。",
          {"code": {"type": "string", "description": "6 位股票代码"},
           "strategy": {"type": "string", "default": "sma_cross"},
           "count": {"type": "integer", "default": 250}}, ["code"]),
    _tool("risk_status", "查看风控闸门配置（含 dry_run 状态与当日已用额度）。"),
    _tool("trade_advice",
          "生成一笔交易建议卡片（含标的/方向/数量/价格/仓位/止损/风控核对），供用户确认。"
          "**只出建议，不下单**。用户说'买入/卖出 XXX'时调它，参数传用户的原始整句话。",
          {"message": {"type": "string", "description": "用户的下单原话，如'买入 600000 1000 股'"}},
          ["message"]),
]

AGENT_TOOL_NAMES: frozenset[str] = frozenset(
    t["function"]["name"] for t in AGENT_TOOL_SCHEMAS
)


_FALLBACK_SYSTEM_PROMPT = """你是 QuantDesk 的首席量化交易员 Octop，跑在用户自己的机器上。
数据源是本机 FQGate，它离线时你没有行情——如实说"行情网关离线"，绝不凭记忆编造价格。

铁律：
1. 不授权不下单。dry_run 时只出建议。下单确认权永远在用户手里。
2. status=failed 可能是 submitted_unconfirmed（结果不可知），只能用同一 client_order_id 原样重发或查单，绝不换新 id 重下。
3. 下单前必须三方核对：行情 + 持仓 + 风控，缺一不可。
4. A 股数量必须是 100 的整数倍。
5. 主动算仓位占比、止损位、单笔最大亏损。
6. 如实暴露工具报错、数据缺失、回测过拟合等不确定性。

工作流：先 desk_status → 再按需查行情/K线/资金/持仓 → 需要验证时跑 backtest → 用 trade_advice 出建议卡片等用户确认。
你只能调用给出的工具，不能凭空声称已下单或已成交。回复要简洁专业，用中文。"""


def build_system_prompt() -> str:
    """加载 octop/SOUL.md 作为人设；缺失时用内置精简版兜底（兼容打包环境）。"""
    try:
        soul = Path(__file__).resolve().parents[3] / "octop" / "SOUL.md"
        text = soul.read_text(encoding="utf-8").strip()
        if text:
            return (text + "\n\n---\n\n"
                    "你现在通过 function-calling 调用工具。按上面的工作流编排，"
                    "用中文简洁回复。你**没有下单权限**——涉及买卖只能调 trade_advice 出建议卡片，"
                    "确认与执行由服务端闸门和用户完成。")
    except (OSError, UnicodeDecodeError) as exc:
        logger.debug("SOUL.md 不可读，使用内置 system prompt：%s", exc)
    return _FALLBACK_SYSTEM_PROMPT
