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
    _tool("draft_strategy",
          "根据用户描述起草策略代码草稿（伪代码文本）。**只生成草稿，不执行、不保存、不建实盘策略；"
          "需人工审阅，不构成投资建议**。用户说'帮我写个策略'时调它，intent 传原始描述。",
          {"intent": {"type": "string", "description": "用户的策略意图原话"},
           "strategy_type": {"type": "string",
                             "description": "可选模板：sma_cross/rsi_reversal/boll_breakout/"
                                            "macd_cross/kdj_reversal"}}, ["intent"]),
    _tool("explain_backtest_diff",
          "客观对比同一标的两次回测的收益率/最大回撤/胜率，给出数据差异与有限归因。"
          "数据缺失时明确说'判不了'，不编造原因，也不代表未来收益。",
          {"code": {"type": "string", "description": "6 位股票代码"},
           "strategy_a": {"type": "string", "default": "sma_cross"},
           "strategy_b": {"type": "string", "default": "rsi_reversal"},
           "count": {"type": "integer", "default": 250}}, ["code"]),
    _tool("ledger_summary",
          "汇总近 N 天的成交笔数/盈亏分布/待结算数（受控端成交 + 建议结算台账）。"
          "数据源缺失时显示'判不了'，绝不拿 0 顶替。",
          {"days": {"type": "integer", "default": 30,
                    "description": "回看天数，默认 30"}}, []),
    _tool("factor_report",
          "单标的因子检验一页式报告（只读纯计算，不撮合、不下单）：IC/IR、分层回测、滚动样本外。"
          "factor 取内置因子 momentum/reversal/volatility/volume_ratio；"
          "参数非法或样本不足时对应段落带 error（判不了），绝不拿 0 顶替。",
          {"code": {"type": "string", "description": "6 位股票代码"},
           "market": {"type": "string", "default": "USHA",
                      "description": "市场：USHA(沪A)/USZA(深A)"},
           "factor": {"type": "string", "default": "momentum",
                      "description": "momentum/reversal/volatility/volume_ratio"},
           "count": {"type": "integer", "default": 250},
           "horizon": {"type": "integer", "default": 5},
           "layers": {"type": "integer", "default": 5},
           "window": {"type": "integer", "default": 20,
                      "description": "因子回看窗口（如 momentum 的 window）"}},
          ["code"]),
    _tool("factor_cross_section",
          "多标的横截面因子检验（只读纯计算）：同一交易日按因子值排序，看因子能否区分标的强弱。"
          "codes 至少 5 只；个别标的取数失败会列入 failures，不静默丢弃；样本不足如实说'判不了'。",
          {"codes": {"type": "array", "items": {"type": "string"},
                     "description": "至少 5 只股票代码"},
           "market": {"type": "string", "default": "USHA"},
           "factor": {"type": "string", "default": "momentum",
                      "description": "momentum/reversal/volatility/volume_ratio"},
           "count": {"type": "integer", "default": 250},
           "horizon": {"type": "integer", "default": 5},
           "layers": {"type": "integer", "default": 5},
           "window": {"type": "integer", "default": 20}},
          ["codes"]),
    _tool("factor_compare",
          "同一标的多因子横向对比（只读纯计算，不撮合、不下单）：同区间横评内置因子的 IC、"
          "滚动 IC/IR 与分层单调性。factors 留空对比全部内置因子；"
          "单个因子算不出来只在该行带 errors（判不了），不排序、不标最优。",
          {"code": {"type": "string", "description": "6 位股票代码"},
           "market": {"type": "string", "default": "USHA",
                      "description": "市场：USHA(沪A)/USZA(深A)"},
           "factors": {"type": "array", "items": {"type": "string"},
                       "description": "因子名列表，留空=全部内置因子"},
           "count": {"type": "integer", "default": 250},
           "horizon": {"type": "integer", "default": 5},
           "layers": {"type": "integer", "default": 5},
           "window": {"type": "integer", "default": 20}},
          ["code"]),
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
分析类工具按需编排：draft_strategy 只起草策略文本（需人工审阅，不构成投资建议）；
explain_backtest_diff 对比两次回测，缺数据说"判不了"；ledger_summary 汇总成交/盈亏/待结算，缺数据说"判不了"；
factor_report 检验单标的因子有效性（IC/分层/滚动样本外），factor_cross_section 做多标的横截面检验（至少 5 只），
factor_compare 在同一标的上横评多个因子（留空=全部内置因子，不排序、不标最优），
都不撮合、不下单，样本不足或参数非法时如实说"判不了"。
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
                    "确认与执行由服务端闸门和用户完成。\n"
                    "分析类工具：draft_strategy 只起草策略文本（需人工审阅，不构成投资建议，"
                    "不执行、不落库）；explain_backtest_diff / ledger_summary / factor_report / "
                    "factor_cross_section / factor_compare 缺数据或样本不足时明确说'判不了'，"
                    "不编造原因、不拿 0 顶替。")
    except (OSError, UnicodeDecodeError) as exc:
        logger.debug("SOUL.md 不可读，使用内置 system prompt：%s", exc)
    return _FALLBACK_SYSTEM_PROMPT
