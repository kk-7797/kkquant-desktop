"""Agent 对话服务：让 QuantDesk 真正像一个 AI 交易员。

设计目标
--------
用户用自然语言和 Octop（首席量化交易员）对话，Agent 按 SOUL.md 的工作流
真实调用工具（查行情、查持仓、跑回测、出建议），并把**每一步工具调用**
展示给用户，最后给出结构化建议卡片。

当前实现：**LLM function-calling 优先，关键词技能路由降级**。
- 配置了 LLM（enabled + api_key）时：走 ReAct 循环，模型自主编排只读/分析工具，
  涉及买卖只能调 trade_advice 出建议卡片——下单确认权始终在服务端闸门 + 用户手里。
- 没配 LLM 时：按关键词匹配技能，技能内部按 SOUL.md 工作流编排工具调用，接口不变。
- 游客态（chat_guest）：**零出网**，永不触达 LLM，只开放白名单技能。
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

from ..advice.models import AdviceCreate
from ..clients.market import MarketService, MarketUnavailable
from ..clients.risk_gate import RiskGate
from ..clients.trader import TraderClient
from ..contracts.agent import ChatResponse, ToolCall
from ..contracts.strategy import TEMPLATES
from .llm_client import (
    AGENT_TOOL_NAMES,
    AGENT_TOOL_SCHEMAS,
    LlmClient,
    LlmCompletion,
    LlmError,
    build_system_prompt,
)
from .ports import LocalAgentPorts

logger = logging.getLogger(__name__)

__all__ = ["AgentService", "ChatResponse", "ToolCall"]


def _summarize(value: Any, limit: int = 180) -> str:
    """把工具返回值压成一行摘要，避免前端展示爆炸。"""
    if value is None:
        return "无返回"
    if isinstance(value, str):
        s = value
    elif isinstance(value, (int, float, bool)):
        s = str(value)
    elif isinstance(value, dict):
        # 只取前几个关键 key
        keys = list(value.keys())[:6]
        s = "{" + ", ".join(f"{k}: {_short(value[k])}" for k in keys) + "}"
    elif isinstance(value, list):
        s = f"列表({len(value)} 项): " + ", ".join(_short(v) for v in value[:3])
    else:
        s = str(value)
    return s if len(s) <= limit else s[:limit] + "…"


def _short(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.4f}"
    s = str(v)
    return s if len(s) <= 30 else s[:30] + "…"


def _compact_factor_section(value: Any) -> Any:
    """裁剪因子报告里的长逐日序列，保留全部统计量/分层/错误字段。

    给模型的 tool 消息上限 4000 字符；完整 ``series`` 逐日数组会把统计量和分层
    挤出上下文，还可能截断成非法 JSON。这里只把 ``series`` / ``ic_series`` 列表
    换成条目数（``series_count``），不更改任何结论字段，error 原样保留。
    """
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if k in ("series", "ic_series") and isinstance(v, list):
                out["series_count"] = len(v)
                continue
            out[k] = _compact_factor_section(v)
        return out
    if isinstance(value, list):
        return [_compact_factor_section(v) for v in value]
    return value


class AgentService:
    """Octop · 首席量化交易员。"""

    # 股票代码提取：6 位数字（A 股）或带市场前缀
    _CODE_RE = re.compile(r"(?:USHA|USHK)?(\d{6})", re.IGNORECASE)

    def __init__(self, market: MarketService, trader: TraderClient,
                 advice: Any, backtest: Any, risk: RiskGate,
                 strategy: Any, llm: LlmClient | None = None,
                 ports: Any = None) -> None:
        self.market = market
        self.trader = trader
        self.advice = advice
        self.backtest_mod = backtest
        self.risk = risk
        self.strategy = strategy
        self.llm = llm
        # 引擎面 I/O（S3 / B4）：默认本进程直接调用；http 模式由 kkcore 侧换成
        # 拉取式驱动的远端面，对话编排本身仍只有这一份。
        self._ports = ports or LocalAgentPorts(self)
        # ReAct 参数：最多几轮工具调用，防止模型死循环烧 token。
        self.max_llm_iterations = 6

    async def _io(self, op: str, payload: dict[str, Any] | None = None) -> Any:
        """一个 I/O 动作：本进程直接执行；http 模式交给客户端代理。"""
        return await self._ports.call(op, payload)

    # ------------------------------------------------------------------
    # 工具调用包装：统一记录轨迹
    # ------------------------------------------------------------------
    async def _tool(self, name: str, args: dict[str, Any],
                    fn: Callable[[], Awaitable[Any]],
                    evidence: dict[str, Any] | None = None) -> tuple[Any, ToolCall]:
        """执行工具调用并记录轨迹。返回 (原始结果, ToolCall)。

        evidence 记录本次调用的数据来源，供前端展开核对；缺省为空字典，
        老代码用 3 个位置参数调用的行为保持不变。
        """
        t0 = time.perf_counter()
        try:
            result = await fn()
            ok = True
            summary = _summarize(result)
        except MarketUnavailable as exc:
            result = None
            ok = False
            summary = f"行情不可用：{exc}"
        except Exception as exc:  # noqa: BLE001
            result = None
            ok = False
            summary = f"调用失败：{exc}"
            logger.warning("agent tool %s failed: %s", name, exc)
        ms = int((time.perf_counter() - t0) * 1000)
        call = ToolCall(name=name, args=args, result=summary, ok=ok,
                        duration_ms=ms, evidence=evidence or {})
        return result, call

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    async def chat(self, message: str) -> ChatResponse:
        msg = message.strip()
        if not msg:
            return ChatResponse(reply="请说点什么——行情、持仓、回测、下单都可以。")

        # P0：配了 LLM 就走 function-calling ReAct；任何异常都降级回关键词路由，
        # 保证"没网/模型抽风"时量化助手照样能用（网关不返回 tool_calls 的老问题也不再致命）。
        if await self._io("llm_ready"):
            try:
                return await self._llm_chat(msg)
            except LlmError as exc:
                logger.warning("LLM 对话失败，降级到关键词技能路由：%s", exc)
            except Exception as exc:  # noqa: BLE001 - 模型侧任何意外都不能让对话挂掉
                logger.exception("LLM 对话意外异常，降级到关键词技能路由：%s", exc)

        return await self._route_chat(msg)

    async def _route_chat(self, msg: str) -> ChatResponse:
        """关键词技能路由（无 LLM 时的降级路径，行为与历史一致）。"""
        skill = self._route(msg)
        handler = getattr(self, f"_skill_{skill}", self._skill_help)
        return await handler(msg)

    # ------------------------------------------------------------------
    # LLM function-calling ReAct 循环
    # ------------------------------------------------------------------
    async def _llm_chat(self, msg: str) -> ChatResponse:
        """模型驱动的 ReAct：模型决定调哪些只读/分析工具，最后汇总成回复。

        安全边界（与 SOUL.md 六条铁律一致）：
        - 工具白名单在 llm_client.AGENT_TOOL_SCHEMAS 里定死，模型看到的就是全部；
        - ``_dispatch_llm_tool`` 再做一次校验，模型即使幻觉出 place_order 也会被拒；
        - 买卖只能走 ``trade_advice``（内部调用 _skill_trade），只产建议卡片，不下单。
        """
        system = build_system_prompt()
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": msg},
        ]
        all_calls: list[ToolCall] = []
        advice_card: dict[str, Any] | None = None
        final_text = ""

        for _ in range(self.max_llm_iterations):
            completion: LlmCompletion = await self._io(
                "llm_chat", {"messages": messages, "tools": AGENT_TOOL_SCHEMAS})
            if completion.content:
                final_text = completion.content
            if not completion.has_tool_calls:
                break

            # assistant 必须先把 tool_calls 原样回写进上下文，再逐条回填结果——
            # OpenAI 兼容协议要求 tool 消息带 tool_call_id，否则下一轮会 400。
            messages.append({
                "role": "assistant",
                "content": completion.content or "",
                "tool_calls": [
                    {"id": tc.id or f"call_{i}", "type": "function",
                     "function": {"name": tc.name,
                                  "arguments": json.dumps(tc.arguments, ensure_ascii=False)}}
                    for i, tc in enumerate(completion.tool_calls)
                ],
            })
            for tc in completion.tool_calls:
                result_text, call, card = await self._dispatch_llm_tool(tc)
                if card is not None:
                    advice_card = card
                all_calls.append(call)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id or "call_0",
                    "content": result_text[:4000],  # 防止 K 线/持仓把上下文撑爆
                })

        if not final_text:
            final_text = self._fallback_react_reply(msg, all_calls, advice_card)
        return ChatResponse(reply=final_text, tool_calls=all_calls, advice_card=advice_card)

    async def _dispatch_llm_tool(self, tc: Any) -> tuple[str, ToolCall, dict[str, Any] | None]:
        """执行模型请求的工具。返回 (给模型的文本, 轨迹, 建议卡片或None)。"""
        name, args = tc.name, tc.arguments
        if name not in AGENT_TOOL_NAMES:
            # 模型幻觉出的工具（尤其 place_order）——明确拒绝，不执行。
            call = ToolCall(name, args, "拒绝：该工具不在 agent 可调用白名单（下单需用户走确认流程）",
                            False, 0)
            return ("该操作不在你的权限内。下单/撤单/改风控必须由用户走确认闸门，"
                    "你只能调 trade_advice 出建议卡片。", call, None)

        async def _summarize_call(label: str, fn: Callable[[], Awaitable[Any]],
                                  evidence: dict[str, Any] | None = None,
                                  as_text: bool = False) -> tuple[str, ToolCall]:
            raw, call = await self._tool(label, args, fn, evidence=evidence)
            if raw is None:
                return call.result, call
            # 分析类工具的返回值是给模型继续推理的结构化数据，摘要会把嵌套字段截没，
            # 这里给模型发完整 JSON；ToolCall.result 仍保留一行摘要供前端展示。
            if as_text:
                return json.dumps(raw, ensure_ascii=False, default=str)[:4000], call
            return _summarize(raw, limit=1500), call

        advice_card: dict[str, Any] | None = None

        if name == "desk_status":
            text, call = await _summarize_call("desk_status", self._status_snapshot)
        elif name == "market_quote":
            secs = args.get("securities") or []
            text, call = await _summarize_call(
                "market_quote", lambda: self._io("quote", {"securities": secs}))
        elif name == "market_klines":
            mk, code = args.get("market") or "USHA", str(args.get("code") or "")
            cnt = int(args.get("count") or 120)
            text, call = await _summarize_call(
                "market_klines",
                lambda: self._io("klines", {"market": mk, "code": code, "count": cnt}))
        elif name == "account_balance":
            text, call = await _summarize_call(
                "account_balance", lambda: self._io("trader", {"kind": "balance"}))
        elif name == "account_position":
            text, call = await _summarize_call(
                "account_position", lambda: self._io("trader", {"kind": "position"}))
        elif name == "orders_active":
            text, call = await _summarize_call(
                "orders_active", lambda: self._io("trader", {"kind": "orders_active"}))
        elif name == "orders_filled":
            text, call = await _summarize_call(
                "orders_filled", lambda: self._io("trader", {"kind": "orders_filled"}))
        elif name == "watchlist":
            text, call = await _summarize_call(
                "watchlist", lambda: self._io("trader", {"kind": "watchlist"}))
        elif name == "risk_status":
            text, call = await _summarize_call("risk_status", self._risk_snapshot)
        elif name == "backtest":
            code = str(args.get("code") or "")
            strategy = str(args.get("strategy") or "sma_cross")
            cnt = int(args.get("count") or 250)
            text, call = await _summarize_call(
                "backtest",
                lambda: self._io("backtest", {
                    "code": code, "strategy": strategy, "count": cnt}))
        elif name == "draft_strategy":
            intent = str(args.get("intent") or "")
            stype = str(args.get("strategy_type") or "")
            text, call = await _summarize_call(
                "draft_strategy",
                lambda: self._draft_strategy(intent, stype),
                evidence={"source": "local:strategy_template", "strategy_type": stype,
                          "executed": False, "persisted": False},
                as_text=True)
        elif name == "explain_backtest_diff":
            code = str(args.get("code") or "")
            strategy_a = str(args.get("strategy_a") or "sma_cross")
            strategy_b = str(args.get("strategy_b") or "rsi_reversal")
            cnt = int(args.get("count") or 250)
            text, call = await _summarize_call(
                "explain_backtest_diff",
                lambda: self._explain_backtest_diff(code, strategy_a, strategy_b, cnt),
                evidence={"source": "fqgate:klines+kernel:backtest", "code": code,
                          "strategy_a": strategy_a, "strategy_b": strategy_b,
                          "count": cnt},
                as_text=True)
        elif name == "ledger_summary":
            days = int(args.get("days") or 30)
            text, call = await _summarize_call(
                "ledger_summary", lambda: self._ledger_summary(days),
                evidence={"source": "trader:orders_filled+position/advice:outcomes",
                          "days": days},
                as_text=True)
        elif name == "factor_report":
            code = str(args.get("code") or "").strip()
            market = str(args.get("market") or "USHA")
            factor = str(args.get("factor") or "momentum")
            cnt = int(args.get("count") or 250)
            horizon = int(args.get("horizon") or 5)
            layers = int(args.get("layers") or 5)
            window = int(args.get("window") or 20)
            text, call = await _summarize_call(
                "factor_report",
                lambda: self._factor_report(code, market, factor,
                                            cnt, horizon, layers, window),
                evidence={"source": "fqgate:klines+factor:report", "code": code,
                          "market": market, "factor": factor, "count": cnt,
                          "horizon": horizon, "layers": layers, "window": window},
                as_text=True)
        elif name == "factor_cross_section":
            raw_codes = args.get("codes") or []
            if isinstance(raw_codes, str):
                raw_codes = re.split(r"[\s,，;；]+", raw_codes)
            codes: list[str] = []
            for item in raw_codes:
                c = str(item).strip()
                if c and c not in codes:
                    codes.append(c)
            market = str(args.get("market") or "USHA")
            factor = str(args.get("factor") or "momentum")
            cnt = int(args.get("count") or 250)
            horizon = int(args.get("horizon") or 5)
            layers = int(args.get("layers") or 5)
            window = int(args.get("window") or 20)
            text, call = await _summarize_call(
                "factor_cross_section",
                lambda: self._factor_cross_section(codes, market, factor,
                                                   cnt, horizon, layers, window),
                evidence={"source": "fqgate:klines+factor:cross_section",
                          "codes": len(codes), "market": market, "factor": factor,
                          "count": cnt, "horizon": horizon, "layers": layers,
                          "window": window},
                as_text=True)
        elif name == "factor_compare":
            raw_factors = args.get("factors") or []
            if isinstance(raw_factors, str):
                raw_factors = re.split(r"[\s,，;；]+", raw_factors)
            factors: list[str] = []
            for item in raw_factors:
                f = str(item).strip()
                if f and f not in factors:
                    factors.append(f)
            code = str(args.get("code") or "").strip()
            market = str(args.get("market") or "USHA")
            cnt = int(args.get("count") or 250)
            horizon = int(args.get("horizon") or 5)
            layers = int(args.get("layers") or 5)
            window = int(args.get("window") or 20)
            text, call = await _summarize_call(
                "factor_compare",
                lambda: self._factor_compare(code, market, factors,
                                             cnt, horizon, layers, window),
                evidence={"source": "fqgate:klines+factor:compare", "code": code,
                          "market": market, "factors": factors or "all",
                          "count": cnt, "horizon": horizon, "layers": layers,
                          "window": window},
                as_text=True)
        elif name == "trade_advice":
            resp = await self._skill_trade(str(args.get("message") or ""))
            advice_card = resp.advice_card
            ok = bool(resp.reply and "⚠️" not in resp.reply[:40])
            call = ToolCall("trade_advice", args, _summarize(resp.reply), ok, 0)
            text = resp.reply
        else:  # 白名单里加了新工具但这里没实现——fail closed
            call = ToolCall(name, args, "工具未实现", False, 0)
            text = "该工具暂未实现。"

        return text, call, advice_card

    async def _status_snapshot(self) -> dict[str, Any]:
        """desk_status：聚合行情/风控状态，给模型一个能判断的快照。"""
        gate_ok, gate_err = await self._market_gate_health()
        return {
            "market_gateway_online": gate_ok,
            "market_gateway_error": gate_err,
            "risk_dry_run": bool(getattr(getattr(self.risk, "cfg", None), "dry_run", None)),
            "risk_configured": self.risk is not None,
        }

    async def _risk_snapshot(self) -> dict[str, Any]:
        cfg = getattr(self.risk, "cfg", None)
        return {
            "dry_run": bool(getattr(cfg, "dry_run", None)),
            "daily_cap": getattr(cfg, "daily_cap", None),
            "max_order_value": getattr(cfg, "max_order_value", None),
        }

    # ------------------------------------------------------------------
    # 分析类工具（只读/只产文本，绝不执行、不落库到实盘策略）
    # ------------------------------------------------------------------
    async def _draft_strategy(self, intent: str,
                              strategy_type: str = "") -> dict[str, Any]:
        """draft_strategy：按模板约定产出策略草稿文本，不 exec、不保存、不下单。

        模板形状参考 strategy/loader.py：bt.Strategy 子类 + 类内 params + next()。
        这里只拼文本；真实执行仍需用户人工审阅后走策略模块的正常流程。
        """
        key = str(strategy_type or "").strip()
        if key not in TEMPLATES:
            # 没指定模板时按意图关键词挑一个最接近的；挑不出就给通用骨架。
            hints = (
                ("rsi", "rsi_reversal"), ("超卖", "rsi_reversal"),
                ("布林", "boll_breakout"), ("macd", "macd_cross"),
                ("kdj", "kdj_reversal"),
                ("均线", "sma_cross"), ("趋势", "sma_cross"),
            )
            lowered = str(intent or "").lower()
            key = next((name for word, name in hints if word in lowered), "")
        meta = TEMPLATES.get(key)
        params = ({k: v["default"] for k, v in meta.params.items()}
                  if meta is not None else {})

        lines = [
            "# 策略草稿（仅文本，未执行、未保存、未建实盘策略）",
            f"# 意图：{intent or '（未填写）'}",
            f"# 参考模板：{key or 'custom（无匹配模板）'}",
            "# 约定：backtrader 风格；class Xxx(bt.Strategy)，params 类内声明，next() 逐 bar 决策。",
            "",
            "def _target_size(cash, price, ratio):",
            "    if price <= 0:",
            "        return 0",
            "    return int(cash * ratio / price // 100 * 100)  # A 股 100 股整数倍",
            "",
            "class DraftStrategy(bt.Strategy):",
            "    params = dict(" + ", ".join(
                f"{k}={v!r}" for k, v in params.items()) + ")",
            "",
            "    def __init__(self):",
            "        # TODO: 声明指标（如 bt.ind.SMA / bt.ind.RSI）",
            "        pass",
            "",
            "    def next(self):",
            "        # TODO: 写清入场/出场条件，并核对仓位与止损",
            "        # 示例：if not self.position and <入场信号>: self.buy(size=_target_size(...))",
            "        pass",
            "",
            "# 需人工审阅，不构成投资建议。",
        ]
        return {
            "intent": intent,
            "strategy_type": key or "custom",
            "template_label": meta.label if meta is not None else "通用骨架",
            "hypothesis": (meta.description if meta is not None
                           else "无匹配模板，仅为骨架，交易假设需人工补充"),
            "params": params,
            "pseudo_code": "\n".join(lines),
            "review_required": True,
            "disclaimer": "需人工审阅，不构成投资建议；只生成草稿文本，不执行、不落库。",
        }

    async def _explain_backtest_diff(self, code: str, strategy_a: str,
                                     strategy_b: str, count: int) -> dict[str, Any]:
        """两次回测的客观差异：收益率/回撤/胜率对比 + 有限归因。

        回测仍走 ``_io("backtest")``（inproc / http 共用同一动作，parity 不变）。
        任一结果缺失就说"判不了"，不编造原因，不把回测当未来收益承诺。
        """
        async def _run(strategy: str) -> dict[str, Any] | None:
            try:
                result = await self._io("backtest", {
                    "code": code, "strategy": strategy, "count": count})
            except Exception as exc:  # noqa: BLE001 - 单次回测失败不影响另一次
                logger.warning("explain_backtest_diff 回测失败(%s)：%s", strategy, exc)
                return None
            return result if isinstance(result, dict) else None

        res_a, res_b = await _run(strategy_a), await _run(strategy_b)
        if res_a is None or res_b is None:
            missing = [label for label, res in (("A", res_a), ("B", res_b))
                       if res is None]
            return {
                "code": code, "comparable": False,
                "reason": f"回测 {','.join(missing)} 缺结果，判不了",
                "note": "数据缺失，判不了；不编造原因。",
            }

        def _num(value: Any) -> float | None:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
            return None

        def _metrics(result: dict[str, Any]) -> dict[str, float | None]:
            trades = result.get("trades") if isinstance(result.get("trades"), dict) else {}
            return {
                "return_pct": _num(result.get("return_pct")
                                   or result.get("total_return_pct")),
                "max_drawdown_pct": _num(result.get("max_drawdown_pct")),
                "win_rate": _num(result.get("win_rate") or trades.get("win_rate")),
            }

        ma, mb = _metrics(res_a), _metrics(res_b)
        labels = (("return_pct", "收益率", False),
                  ("max_drawdown_pct", "最大回撤", True),
                  ("win_rate", "胜率", False))
        comparison: dict[str, Any] = {}
        unknown: list[str] = []
        for key, label, smaller_is_better in labels:
            va, vb = ma[key], mb[key]
            if va is None or vb is None:
                comparison[key] = {"label": label, "a": va, "b": vb,
                                   "delta": None, "verdict": "判不了"}
                unknown.append(label)
                continue
            delta = round(vb - va, 4)
            if smaller_is_better:
                verdict = ("B 回撤更小" if delta < 0 else
                           "A 回撤更小" if delta > 0 else "持平")
            else:
                verdict = "B 更优" if delta > 0 else "A 更优" if delta < 0 else "持平"
            comparison[key] = {"label": label, "a": va, "b": vb,
                               "delta": delta, "verdict": verdict}

        if unknown:
            attribution = (f"{'、'.join(unknown)}数据缺失，判不了；"
                           "只用已有数据做客观对比，不推测原因。")
        else:
            attribution = (
                f"两次回测仅策略不同（A={strategy_a}, B={strategy_b}），"
                f"标的 {code}、样本 {count} 根、资金口径一致；"
                "差异只能确定来自策略实现或成交路径，具体原因需看策略源码与逐笔成交，"
                "现有汇总数据判不了。")
        return {
            "code": code, "strategy_a": strategy_a, "strategy_b": strategy_b,
            "count": count, "comparison": comparison, "attribution": attribution,
            "note": "以上为回测客观统计，不代表未来收益；不构成投资建议。",
        }

    async def _factor_compare(self, code: str, market: str, factors: list[str],
                              count: int, horizon: int, layers: int,
                              window: int) -> dict[str, Any]:
        """factor_compare：同一标的横评多个因子（只读纯计算，不撮合、不下单）。

        取数复用 ``klines`` I/O 端口；``factors`` 为空表示全部内置因子。
        单个因子未知或样本不足只在该行带 ``errors``，不影响其他因子、也不排序。
        """
        if not code:
            raise ValueError("缺少股票代码 code")
        _source, bars = await self._io(
            "klines", {"market": market, "code": code, "count": int(count)})
        if not bars:
            raise ValueError("行情源未返回 K 线，多因子横评判不了")
        from ..factor import factor_compare

        return factor_compare(list(bars), factors or None, horizon=horizon,
                              layers=layers, params={"window": window})

    async def _factor_report(self, code: str, market: str, factor: str,
                             count: int, horizon: int, layers: int,
                             window: int) -> dict[str, Any]:
        """factor_report：单标的因子一页式报告（只读纯计算，不撮合、不下单）。

        取数走现有 ``klines`` I/O 端口（本进程/HTTP 模式共用）；样本不足、参数非法或
        常数退化由纯函数在对应段落返回 ``error``——原样透传，不拿 0 顶替。
        """
        if not code:
            raise ValueError("缺少股票代码 code")
        _source, bars = await self._io(
            "klines", {"market": market, "code": code, "count": int(count)})
        if not bars:
            raise ValueError("行情源未返回 K 线，因子检验判不了")
        from ..factor import factor_report

        report = factor_report(list(bars), factor, horizon=horizon, layers=layers,
                               params={"window": window})
        return _compact_factor_section(report)

    async def _factor_cross_section(self, codes: list[str], market: str,
                                    factor: str, count: int, horizon: int,
                                    layers: int, window: int) -> dict[str, Any]:
        """factor_cross_section：多标的横截面报告（逐只取数，失败标的记 failures）。

        与 API 语义一致：至少 5 只标的；个别取数失败不静默丢弃，列入 ``failures``；
        全部失败时显性报错（不编造截面结论）。
        """
        if len(codes) < 5:
            raise ValueError(f"横截面至少需要 5 只标的，当前 {len(codes)} 只")
        bars_by_code: dict[str, list[dict[str, Any]]] = {}
        failures: list[dict[str, str]] = []
        unavailable = 0
        for c in codes:
            try:
                _source, rows = await self._io(
                    "klines", {"market": market, "code": c, "count": int(count)})
            except MarketUnavailable as exc:
                unavailable += 1
                failures.append({"code": c, "reason": str(exc)})
                continue
            except Exception as exc:  # noqa: BLE001 - 单只失败记录后继续，不拖垮整次截面
                failures.append({"code": c, "reason": str(exc)})
                continue
            if not rows:
                failures.append({"code": c, "reason": "行情源未返回 K 线"})
            else:
                bars_by_code[c] = list(rows)
        if not bars_by_code:
            if unavailable == len(codes):
                raise MarketUnavailable("所有标的行情均不可用")
            raise ValueError("所有标的取数失败，横截面判不了")
        from ..factor import cross_section_report

        report = cross_section_report(
            bars_by_code, factor, horizon=horizon, layers=layers,
            params={"window": window})
        # 失败标的与覆盖数放前面：给模型的 tool 消息即使截断也能先看到失败信息
        return {
            "factor": report.get("factor", factor),
            "requestedCodes": len(codes),
            "availableCodes": len(bars_by_code),
            "failures": failures,
            "ic": _compact_factor_section(report.get("ic")),
            "layered": _compact_factor_section(report.get("layered")),
        }

    async def _ledger_summary(self, days: int) -> dict[str, Any]:
        """ledger_summary：近 N 天成交/盈亏/待结算摘要，缺数据源头写"判不了"。

        受控端查询仍走 ``_io("trader")``；结算/已执行建议读 AgentService 持有的
        advice 服务（与 _skill_trade 落库同一实例，http 模式下它在 kkcore 侧）。
        受控端 orders_filled 是当日口径，days 只对结算记录窗口生效。
        """
        unknown = "判不了"
        filled_items: list[Any] | None = None
        positions: list[Any] | None = None
        try:
            filled = await self._io("trader", {"kind": "orders_filled"})
            if filled and getattr(filled, "ok", False):
                filled_items = list(
                    (getattr(filled, "envelope", {}) or {}).get("items") or [])
        except Exception as exc:  # noqa: BLE001
            logger.warning("ledger_summary 成交查询失败：%s", exc)
        try:
            pos = await self._io("trader", {"kind": "position"})
            if pos and getattr(pos, "ok", False):
                positions = list(
                    (getattr(pos, "envelope", {}) or {}).get("positions") or [])
        except Exception as exc:  # noqa: BLE001
            logger.warning("ledger_summary 持仓查询失败：%s", exc)

        outcomes: list[Any] | None = None
        executed: list[Any] | None = None
        advice = getattr(self, "advice", None)
        if advice is not None:
            try:
                fetch_outcomes = getattr(advice, "list_outcomes", None)
                if fetch_outcomes is not None:
                    outcomes = list(await fetch_outcomes() or [])
            except Exception as exc:  # noqa: BLE001
                logger.warning("ledger_summary 结算记录查询失败：%s", exc)
            try:
                fetch_advice = getattr(advice, "list", None)
                if fetch_advice is not None:
                    executed = list(await fetch_advice(status="executed") or [])
            except Exception as exc:  # noqa: BLE001
                logger.warning("ledger_summary 已执行建议查询失败：%s", exc)

        if outcomes is not None:
            cutoff = (date.today() - timedelta(days=days)).isoformat()
            kept = []
            for item in outcomes:
                row = item if isinstance(item, dict) else None
                settle_date = (row or {}).get("settle_date") if row else None
                if settle_date is None:
                    settle_date = getattr(item, "settle_date", None)
                # 没有结算日期就无法判窗口，保留并如实说明（不拿 0 顶替）
                if settle_date is None or str(settle_date) >= cutoff:
                    kept.append(item)
            outcomes = kept

        distribution: dict[str, Any] = {"win": unknown, "loss": unknown, "flat": unknown}
        if outcomes is not None:
            distribution = {key: 0 for key in ("win", "loss", "flat")}
            for item in outcomes:
                row = item if isinstance(item, dict) else None
                state = ((row or {}).get("outcome") if row else None)
                if state is None:
                    state = getattr(item, "outcome", "flat")
                state = str(state or "flat")
                if state in distribution:
                    distribution[state] += 1

        pending: int | str = unknown
        if executed is not None and outcomes is not None:
            settled_ids = set()
            for item in outcomes:
                row = item if isinstance(item, dict) else None
                advice_id = ((row or {}).get("advice_id") if row else None)
                if advice_id is None:
                    advice_id = getattr(item, "advice_id", None)
                if advice_id:
                    settled_ids.add(str(advice_id))
            pending = 0
            for item in executed:
                row = item if isinstance(item, dict) else None
                advice_id = ((row or {}).get("id") if row else None)
                if advice_id is None:
                    advice_id = getattr(item, "id", None)
                if advice_id and str(advice_id) not in settled_ids:
                    pending += 1

        notes: list[str] = []
        if filled_items is None:
            notes.append("成交笔数判不了：受控端未返回成交明细")
        if positions is None:
            notes.append("持仓数判不了：受控端未返回持仓")
        if distribution["win"] == unknown:
            notes.append("盈亏分布判不了：结算台账不可用")
        if pending == unknown:
            notes.append("待结算数判不了：建议台账或结算记录不可用")
        return {
            "days": days,
            "filled_count": len(filled_items) if filled_items is not None else unknown,
            "position_count": len(positions) if positions is not None else unknown,
            "pnl_distribution": distribution,
            "pending_settlement": pending,
            "notes": notes,
            "note": "受控端 orders_filled 为当日口径；days 仅用于结算记录窗口。"
                    "缺数据源头就写判不了，不拿 0 顶替。",
        }

    def _fallback_react_reply(self, msg: str, calls: list[ToolCall],
                              card: dict[str, Any] | None) -> str:
        """模型跑满迭代却没产出文本时的兜底：至少基于已执行工具给个交代。"""
        if not calls:
            return "这次没能完成分析，请换个说法再试（或直接说“帮助”看我能做什么）。"
        lines = ["我查到了这些信息："]
        for c in calls:
            lines.append(f"- {c.name}：{c.result}")
        if card:
            lines.append("\n已生成建议卡片，请你确认后再执行。")
        else:
            lines.append("\n以上为客观数据，买卖决策需要你确认。")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # 游客态入口（PA-02）：仅开放 help / diagnose，禁 trade 等，advice_card 恒 null
    # ------------------------------------------------------------------
    GUEST_SKILLS = ("help", "diagnose")
    # 被锁的技能 → 用户看得懂的名字。回复里逐个点名，并统一说"登录后可用"，
    # 别让游客以为只是没找到入口（T39 要求这几项明确回"登录后可用"）。
    GUEST_LOCKED_NAMES = {
        "briefing": "盘前简报",
        "trade": "下单建议",
        "review": "持仓复盘",
        "scan": "信号扫描",
        "risk_check": "风险体检",
    }

    async def chat_guest(self, message: str) -> ChatResponse:
        """游客体验模式的对话入口：零出网、白名单技能、不返回建议卡片。"""
        msg = message.strip()
        if not msg:
            return ChatResponse(
                reply="单机模式：说说你想诊断的标的（例如“诊断 600519”），"
                      "或输入“帮助”看看能做什么。"
            )
        skill = self._route(msg)
        if skill not in self.GUEST_SKILLS:
            locked = "、".join(self.GUEST_LOCKED_NAMES.values())
            return ChatResponse(
                reply=(f"单机模式只开放「诊断 / 帮助」。{locked} 等能力登录后可用。"),
                tool_calls=[],
                advice_card=None,
            )
        if skill == "help":
            # 游客帮助不能照搬登录态帮助：那份文案会把"买入 600000"写成能做的事
            return self._skill_help_guest()
        handler = getattr(self, f"_skill_{skill}", self._skill_help)
        resp = await handler(msg)
        # 游客态绝不返回结构化建议卡片（避免诱导交易）
        resp.advice_card = None
        return resp

    def _skill_help_guest(self) -> ChatResponse:
        locked = "、".join(self.GUEST_LOCKED_NAMES.values())
        reply = (
            "单机模式：全部能力跑在你这台机器上，不出网、不调云端模型。\n\n"
            "现在能用：\n"
            "• **帮助** —— 看看这个模式能做什么\n"
            "• **诊断 600519** —— 拉本机行情做技术面 + 跑一次本地回测，只给客观数据\n\n"
            f"**{locked}** 登录后可用（这些要走云端数据与你自己的账户）。\n"
            "单机模式不返回买卖建议卡片，也不保存交易凭证。"
        )
        return ChatResponse(reply=reply, advice_card=None)

    def _route(self, msg: str) -> str:
        m = msg.lower()
        if any(k in m for k in ("盘前", "简报", "早报")):
            return "briefing"
        if any(k in m for k in ("诊断", "分析", "看看", "怎么样", "技术面")):
            return "diagnose"
        if any(k in m for k in ("买", "卖", "下单", "建仓", "平仓")) and self._CODE_RE.search(msg):
            return "trade"
        if any(k in m for k in ("复盘", "盘后", "今日", "盈亏")):
            return "review"
        if any(k in m for k in ("扫描", "信号", "选股", "异动")):
            return "scan"
        if any(k in m for k in ("风险", "体检", "仓位", "集中度")):
            return "risk_check"
        if any(k in m for k in ("你好", "hi", "hello", "在吗", "能做什么", "帮助")):
            return "help"
        return "help"

    # ------------------------------------------------------------------
    # 技能：帮助
    # ------------------------------------------------------------------
    async def _skill_help(self, msg: str) -> ChatResponse:
        reply = (
            "我是 QuantDesk 的首席量化交易员 **Octop**，跑在你自己的机器上。\n\n"
            "我能做这些事（直接说就行）：\n"
            "• **盘前简报** —— 查系统状态、持仓、可用资金、自选股异动\n"
            "• **诊断 600000** —— 拉 K 线做技术分析 + 回测，给买卖依据\n"
            "• **买入 600000 1000 股** —— 走完整流程：行情+持仓+风控核对后出建议卡片，等你确认\n"
            "• **盘后复盘** —— 今日成交、浮动盈亏、操作得失\n"
            "• **扫描信号** —— 自选股批量跑因子，输出信号清单\n"
            "• **风险体检** —— 持仓集中度、日内额度、风控配置\n\n"
            "下单前我会先核对行情和风控，dry_run 开启时只出建议不下单。"
        )
        return ChatResponse(reply=reply)

    # ------------------------------------------------------------------
    # 技能：盘前简报
    # ------------------------------------------------------------------
    async def _market_gate_health(self) -> tuple[bool, str]:
        """行情网关（FQGate）健康探测。

        与 ``/api/health`` 的 ``market.online`` 同判据（都只看网关健康端点），
        用于把「网关真的不可达」和「网关在线但这次取不到报价」区分开——
        否则行情源未登录 / 该标的无数据 / 上游延迟都会被笼统说成
        「行情网关离线」，与客户端状态条显示的「行情在线」自相矛盾。
        """
        return await self._io("gate_health")

    async def _skill_briefing(self, msg: str) -> ChatResponse:
        calls: list[ToolCall] = []

        # 1. 系统状态（行情网关 + 受控端 + 风控）
        market_ok = False
        gate_ok, gate_err = False, ""
        try:
            source, _ = await self._io("quote", {"securities": ["USHA600000"]})
            market_ok = True
            calls.append(ToolCall("market_quote", {"securities": ["USHA600000"]},
                                  f"行情在线（来源：{source}）", True, 0))
        except MarketUnavailable as exc:
            calls.append(ToolCall("market_quote", {"securities": ["USHA600000"]},
                                  f"行情离线：{exc}", False, 0))
            # 报价失败不等于网关挂了：再探一次网关健康，避免把"取不到报价"
            # 说成"行情网关离线"（客户端状态条读的是同一个健康判据）。
            gate_ok, gate_err = await self._market_gate_health()

        # 2. 可用资金
        bal, call = await self._tool("account_balance", {}, lambda: self._io("trader", {"kind": "balance"}))
        calls.append(call)
        cash = None
        if bal and getattr(bal, "ok", False):
            env = getattr(bal, "envelope", {}) or {}
            cash = env.get("available_cash") or env.get("cash") or env.get("total_assets")

        # 3. 持仓
        pos, call = await self._tool("account_position", {}, lambda: self._io("trader", {"kind": "position"}))
        calls.append(call)
        positions = []
        if pos and getattr(pos, "ok", False):
            positions = (getattr(pos, "envelope", {}) or {}).get("positions") or []

        # 4. 自选股
        wl, call = await self._tool("watchlist", {}, lambda: self._io("trader", {"kind": "watchlist"}))
        calls.append(call)
        watchlist = []
        if wl and getattr(wl, "ok", False):
            watchlist = (getattr(wl, "envelope", {}) or {}).get("items") or []

        # 组装回复
        lines = ["## 盘前简报"]
        lines.append(f"- 行情：{'在线' if market_ok else ('网关在线，但报价不可用' if gate_ok else '离线（无法判断价格）')}")
        lines.append(f"- 风控模式：{'DRY-RUN（只审计不下单）' if self.risk.cfg.dry_run else '实盘'}")
        if cash is not None:
            lines.append(f"- 可用资金：¥{float(cash):,.2f}")
        else:
            lines.append("- 可用资金：受控端离线，无法获取")
        lines.append(f"- 持仓：{len(positions)} 只")
        for p in positions[:5]:
            name = p.get("name") or p.get("stock_name") or p.get("code", "?")
            qty = p.get("qty") or p.get("amount") or 0
            lines.append(f"  · {name} × {qty}")
        lines.append(f"- 自选股：{len(watchlist)} 只")

        if not market_ok:
            if gate_ok:
                lines.append(
                    "\n⚠️ 行情网关在线，但这次没取到实时报价"
                    "（常见原因：行情源未登录/游客行情受限、该标的暂无数据、"
                    "行情上游延迟）。技术分析与下单需要可用报价。")
            else:
                lines.append(
                    f"\n⚠️ 行情网关离线（{gate_err or '不可达'}），"
                    "今日无法做技术分析与下单。")

        return ChatResponse(reply="\n".join(lines), tool_calls=calls)

    # ------------------------------------------------------------------
    # 技能：诊断个股
    # ------------------------------------------------------------------
    async def _skill_diagnose(self, msg: str) -> ChatResponse:
        calls: list[ToolCall] = []
        m = self._CODE_RE.search(msg)
        if not m:
            return ChatResponse(reply="请告诉我股票代码，例如：诊断 600000", tool_calls=calls)
        code = m.group(1)
        secid = f"USHA{code}"

        # 1. 实时行情
        _, call = await self._tool("market_quote", {"securities": [secid]},
                                    lambda: self._io("quote", {"securities": [secid]}))
        calls.append(call)
        if not call.ok:
            gate_ok, gate_err = await self._market_gate_health()
            reason = ("行情网关在线，但取不到该股的实时报价"
                      "（行情源未登录/游客行情受限、代码无数据或上游延迟）"
                      if gate_ok
                      else f"行情网关离线（{gate_err or '不可达'}）")
            return ChatResponse(
                reply=f"无法诊断 {code}：{reason}，我没有现价和 K 线，不能凭记忆编造。",
                tool_calls=calls)

        # 2. K 线（最近 250 根日线）
        result, call = await self._tool(
            "market_klines", {"market": "USHA", "code": code, "count": 250},
            lambda: self._io("klines", {"market": "USHA", "code": code, "count": 250}))
        calls.append(call)
        if not call.ok or not result:
            return ChatResponse(reply=f"{code}：K 线获取失败。", tool_calls=calls)
        _, klines = result

        # 3. 简单技术分析
        closes = [float(k.get("close", k.get("C", 0))) for k in klines if k.get("close") is not None or k.get("C") is not None]
        closes = [c for c in closes if c > 0]
        ma5 = sum(closes[-5:]) / 5 if len(closes) >= 5 else None
        ma20 = sum(closes[-20:]) / 20 if len(closes) >= 20 else None
        ma60 = sum(closes[-60:]) / 60 if len(closes) >= 60 else None
        last = closes[-1] if closes else 0

        # 4. 回测（双均线）
        bt_result, call = await self._tool(
            "backtest", {"strategy": "sma_cross", "count": 250},
            lambda: self._io("backtest", {
                "code": code, "strategy": "sma_cross", "count": 250}))
        calls.append(call)

        # 组装回复
        lines = [f"## 诊断 {code}"]
        lines.append(f"- 现价：{last:.2f}")
        if ma5 and ma20:
            trend = "多头排列" if ma5 > ma20 > (ma60 or ma20) else "空头排列" if ma5 < ma20 else "震荡"
            lines.append(f"- 均线：MA5={ma5:.2f}, MA20={ma20:.2f}" + (f", MA60={ma60:.2f}" if ma60 else "") + f" → {trend}")
        if bt_result and isinstance(bt_result, dict):
            ret = bt_result.get("return_pct") or bt_result.get("total_return_pct")
            dd = bt_result.get("max_drawdown_pct")
            if ret is not None:
                lines.append(f"- 双均线回测(250日)：收益率 {float(ret)*100:.1f}%，最大回撤 {float(dd or 0)*100:.1f}%")
        lines.append("\n**结论**：以上为客观数据，买卖决策需结合你的仓位和风控。")

        return ChatResponse(reply="\n".join(lines), tool_calls=calls)

    # ------------------------------------------------------------------
    # 技能：下单建议
    # ------------------------------------------------------------------
    async def _skill_trade(self, msg: str) -> ChatResponse:
        calls: list[ToolCall] = []
        m = self._CODE_RE.search(msg)
        if not m:
            return ChatResponse(reply="请告诉我股票代码，例如：买入 600000 1000 股", tool_calls=calls)
        code = m.group(1)
        secid = f"USHA{code}"
        side = "sell" if "卖" in msg else "buy"

        # 提取数量：先移除股票代码，避免把 600519 这种 6 位代码误当成数量；
        # 再优先匹配带"股/手"单位的数字（如"100 股"），最后退回任意数字。
        without_code = msg.replace(code, " ", 1) if code else msg
        qty_m = re.search(r"(\d+)\s*(股|手)", without_code)
        if not qty_m:
            qty_m = re.search(r"(\d+)", without_code)
        qty = int(qty_m.group(1)) if qty_m else 100
        if qty % 100 != 0:
            return ChatResponse(
                reply=f"⚠️ A 股数量必须是 100 的整数倍，你给的是 {qty} 股，无法下单。",
                tool_calls=calls)

        # 1. 查现价
        result, call = await self._tool(
            "market_quote", {"securities": [secid]},
            lambda: self._io("quote", {"securities": [secid]}))
        calls.append(call)
        if not call.ok:
            return ChatResponse(
                reply=f"无法下单 {code}：行情离线，不知道现价。按铁律，缺行情不下单。",
                tool_calls=calls)
        _, quote = result

        price = None
        if isinstance(quote, dict):
            for k in ("last", "price", "latest", "close"):
                for _sec_key, sec_val in quote.items():
                    if isinstance(sec_val, dict) and k in sec_val:
                        price = float(sec_val[k])
                        break
                if price:
                    break

        # 2. 查可用资金（买入时）
        cash = None
        if side == "buy":
            bal, call = await self._tool("account_balance", {}, lambda: self._io("trader", {"kind": "balance"}))
            calls.append(call)
            if bal and getattr(bal, "ok", False):
                env = getattr(bal, "envelope", {}) or {}
                cash = env.get("available_cash") or env.get("cash")

        # 3. 风控检查
        risk_call = None
        if price and self.risk:
            verdict = await self._io("risk_check", {
                "side": side, "symbol": code, "amount": qty, "price": price})
            risk_call = ToolCall(
                "risk_check",
                {"side": side, "symbol": code, "amount": qty, "price": price},
                f"{'通过' if verdict.ok else '拦截'}：{verdict.reason}",
                verdict.ok, 0)
            calls.append(risk_call)

        # 组装建议卡片
        card = None
        lines = [f"## 交易建议：{'卖出' if side == 'sell' else '买入'} {code}"]
        if price:
            order_value = price * qty
            lines.append(f"- 方向：{'卖出' if side == 'sell' else '买入'}")
            lines.append(f"- 数量：{qty} 股（100 的整数倍 ✓）")
            lines.append(f"- 限价：{price:.2f}（现价）")
            lines.append(f"- 预估金额：¥{order_value:,.2f}")
            if cash is not None:
                lines.append(f"- 占可用资金：{order_value / float(cash) * 100:.1f}%")
            if risk_call and not risk_call.ok:
                lines.append(f"\n⚠️ 风控拦截：{risk_call.result}")
            else:
                lines.append(f"\n风控模式：{'DRY-RUN — 确认后只记录不提交' if self.risk.cfg.dry_run else '实盘 — 确认后提交'}")
                # 建议落库，返回 advice_id 供前端确认/拒绝
                try:
                    advice = await self.advice.create(AdviceCreate(
                        symbol=code, market="USHA", side=side, qty=qty,
                        price_ref=price,
                        stop_loss=round(price * 0.95, 2) if side == "buy" else None,
                        position_pct=round(order_value / float(cash) * 100, 1) if cash else None,
                        thesis=f"Octop 对话生成：{'买入' if side == 'buy' else '卖出'} {code} {qty}股，限价 {price:.2f}",
                        confidence="medium",
                        evidence={"source": "chat", "price": price, "order_value": order_value},
                        source="octop"))
                    card = {
                        "advice_id": advice.id,
                        "symbol": code, "side": side, "qty": qty, "price": price,
                        "amount": order_value,
                        "dry_run": self.risk.cfg.dry_run,
                        "status": "proposed",
                    }
                except Exception as exc:  # noqa: BLE001
                    logger.warning("advice 落库失败：%s", exc)
                    card = {
                        "advice_id": None,
                        "symbol": code, "side": side, "qty": qty, "price": price,
                        "amount": order_value,
                        "dry_run": self.risk.cfg.dry_run,
                        "status": "proposed",
                    }
        else:
            lines.append("未能获取现价，无法给出精确建议。")

        lines.append("\n请确认是否执行。")
        return ChatResponse(reply="\n".join(lines), tool_calls=calls, advice_card=card)

    # ------------------------------------------------------------------
    # 技能：盘后复盘
    # ------------------------------------------------------------------
    async def _skill_review(self, msg: str) -> ChatResponse:
        calls: list[ToolCall] = []

        # 1. 今日成交
        filled, call = await self._tool("orders_filled", {}, lambda: self._io("trader", {"kind": "orders_filled"}))
        calls.append(call)
        fills = []
        if filled and getattr(filled, "ok", False):
            fills = (getattr(filled, "envelope", {}) or {}).get("items") or []

        # 2. 当前持仓
        pos, call = await self._tool("account_position", {}, lambda: self._io("trader", {"kind": "position"}))
        calls.append(call)
        positions = []
        if pos and getattr(pos, "ok", False):
            positions = (getattr(pos, "envelope", {}) or {}).get("positions") or []

        lines = ["## 盘后复盘"]
        lines.append(f"- 今日成交：{len(fills)} 笔")
        for f in fills[:8]:
            side = "买入" if f.get("side") in ("buy", "B") else "卖出"
            lines.append(f"  · {side} {f.get('code', '?')} {f.get('qty', f.get('amount', 0))}股 @ {f.get('price', '?')}")

        lines.append(f"- 当前持仓：{len(positions)} 只")
        total_pnl = 0.0
        for p in positions:
            name = p.get("name") or p.get("code", "?")
            qty = p.get("qty") or p.get("amount") or 0
            cost = float(p.get("cost_price") or p.get("cost") or 0)
            cur = float(p.get("current_price") or p.get("price") or 0)
            pnl = (cur - cost) * qty if cost and cur else 0
            total_pnl += pnl
            if pnl:
                lines.append(f"  · {name} × {qty}：浮动盈亏 ¥{pnl:+,.2f}")
        if positions:
            lines.append(f"\n持仓合计浮动盈亏：¥{total_pnl:+,.2f}")

        if not fills and not positions:
            lines.append("\n（受控端离线，无法获取成交与持仓数据）")

        return ChatResponse(reply="\n".join(lines), tool_calls=calls)

    # ------------------------------------------------------------------
    # 技能：扫描信号
    # ------------------------------------------------------------------
    async def _skill_scan(self, msg: str) -> ChatResponse:
        calls: list[ToolCall] = []

        wl, call = await self._tool("watchlist", {}, lambda: self._io("trader", {"kind": "watchlist"}))
        calls.append(call)
        watchlist = []
        if wl and getattr(wl, "ok", False):
            watchlist = (getattr(wl, "envelope", {}) or {}).get("items") or []

        if not watchlist:
            return ChatResponse(
                reply="自选股为空，无法扫描。请先在交易客户端添加自选股。",
                tool_calls=calls)

        lines = [f"## 信号扫描（{len(watchlist)} 只自选股）"]
        signals = []
        for item in watchlist[:10]:
            code = str(item.get("code") or item.get("stock_no") or "")
            name = item.get("name") or code
            f"USHA{code}" if code.isdigit() else code
            result, call = await self._tool(
                "market_klines", {"market": "USHA", "code": code, "count": 60},
                lambda c=code: self._io(
                    "klines", {"market": "USHA", "code": c, "count": 60}))
            calls.append(call)
            if not call.ok or not result:
                continue
            _, klines = result
            closes = [float(k.get("close", k.get("C", 0))) for k in klines
                      if k.get("close") is not None or k.get("C") is not None]
            closes = [c for c in closes if c > 0]
            if len(closes) < 20:
                continue
            ma5 = sum(closes[-5:]) / 5
            ma20 = sum(closes[-20:]) / 20
            last = closes[-1]
            prev_ma5 = sum(closes[-6:-1]) / 5 if len(closes) >= 6 else ma5
            # 金叉信号
            if prev_ma5 <= ma20 and ma5 > ma20:
                signals.append((name, code, "MA5 上穿 MA20（金叉）", last))
            elif prev_ma5 >= ma20 and ma5 < ma20:
                signals.append((name, code, "MA5 下穿 MA20（死叉）", last))

        if signals:
            for name, code, sig, last in signals:
                lines.append(f"- **{name}**({code})：{sig}，现价 {last:.2f}")
        else:
            lines.append("今日无明显均线交叉信号。")

        return ChatResponse(reply="\n".join(lines), tool_calls=calls)

    # ------------------------------------------------------------------
    # 技能：风险体检
    # ------------------------------------------------------------------
    async def _skill_risk_check(self, msg: str) -> ChatResponse:
        calls: list[ToolCall] = []

        pos, call = await self._tool("account_position", {}, lambda: self._io("trader", {"kind": "position"}))
        calls.append(call)
        positions = []
        if pos and getattr(pos, "ok", False):
            positions = (getattr(pos, "envelope", {}) or {}).get("positions") or []

        bal, call = await self._tool("account_balance", {}, lambda: self._io("trader", {"kind": "balance"}))
        calls.append(call)
        total_assets = 0.0
        if bal and getattr(bal, "ok", False):
            env = getattr(bal, "envelope", {}) or {}
            total_assets = float(env.get("total_assets") or env.get("cash") or 0)

        lines = ["## 风险体检"]
        lines.append(f"- 风控模式：{'DRY-RUN（只审计）' if self.risk.cfg.dry_run else '实盘'}")
        lines.append(f"- 总资产：¥{total_assets:,.2f}" if total_assets else "- 总资产：无法获取")

        if positions and total_assets:
            lines.append(f"- 持仓数量：{len(positions)} 只")
            max_weight = 0.0
            for p in positions:
                mv = float(p.get("market_value") or 0)
                if not mv:
                    qty = p.get("qty") or p.get("amount") or 0
                    price = float(p.get("current_price") or p.get("price") or 0)
                    mv = qty * price
                weight = mv / total_assets * 100 if total_assets else 0
                max_weight = max(max_weight, weight)
                name = p.get("name") or p.get("code", "?")
                lines.append(f"  · {name}：市值 ¥{mv:,.0f}，占比 {weight:.1f}%")
            lines.append(f"- 最大单票占比：{max_weight:.1f}%" + (" ⚠️ 超过 30% 建议分散" if max_weight > 30 else " ✓"))
        else:
            lines.append("- 持仓：无法获取（受控端可能离线）")

        lines.append(f"- 日内累计上限：¥{self.risk.cfg.daily_cap:,.0f}" if self.risk.cfg.daily_cap else "- 日内累计上限：不限")
        lines.append(f"- 单笔金额上限：¥{self.risk.cfg.max_order_value:,.0f}" if self.risk.cfg.max_order_value else "- 单笔金额上限：不限")

        return ChatResponse(reply="\n".join(lines), tool_calls=calls)
