"""W5-4：本地 AI 解释回测。

DoD（§3 W5-4）：**解释中出现的每个数字都能在报告里找到同值**。

这条 DoD 决定了两件事：
1. **不生成自由文本**。所有句子里的数字都由程序从报告/运行记录里取出来再插进字符串，
   不写"回撤大概四成"这类概括，也不做"回撤是亏损的 3.3 倍"这类派生计算——派生值在
   报告里找不到同值，会让 DoD 名存实亡。
2. **解释自带校验**。`verify_numbers()` 事后把文本里所有数字抠出来，逐个回报告核对，
   结果写进 `verification`。测试与运行期都断言 `passed=True`；这条不靠"我们写得小心"。
"""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .draft import ASSUMPTION_SPECS
from .models import Strategy, StrategyBacktest
from .templates import TEMPLATES

_ASSUMPTION_LABELS = {spec["key"]: spec["label"] for spec in ASSUMPTION_SPECS}

__all__ = [
    "BacktestExplanation",
    "ExplainCheck",
    "ExplainPoint",
    "NumberVerification",
    "build_envelope",
    "build_explanation",
    "verify_numbers",
]

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
# 这些路径下的字符串里的数字算"报告里有的"（标的代码、日期、假设文本本身就是报告的一部分）
_TEXT_NUM_PATHS = ("run.", "assumptions.")


class ExplainPoint(BaseModel):
    key: str
    text: str
    refs: list[str] = Field(default_factory=list)


class ExplainCheck(BaseModel):
    key: str
    label: str
    verdict: Literal["ok", "warn", "unknown"] = "ok"
    detail: str = ""
    refs: list[str] = Field(default_factory=list)


class NumberVerification(BaseModel):
    total: int = 0
    verified: int = 0
    unverified: list[str] = Field(default_factory=list)
    passed: bool = False


class BacktestExplanation(BaseModel):
    strategy_id: str
    backtest_id: str
    generated_at: str
    has_report: bool = False
    market_source: str = ""
    metrics: list[ExplainPoint] = Field(default_factory=list)
    sample: list[ExplainPoint] = Field(default_factory=list)
    overfitting: list[ExplainCheck] = Field(default_factory=list)
    failure_conditions: list[ExplainPoint] = Field(default_factory=list)
    limits: list[str] = Field(default_factory=list)
    verification: NumberVerification = Field(default_factory=NumberVerification)


def build_envelope(strategy: Strategy, backtest: StrategyBacktest) -> dict[str, Any]:
    """解释与校验共用的"报告"边界：回测结果 + 这次运行的参数 + 策略假设 + 模板声明。"""
    params = {k: v for k, v in (strategy.params or {}).items()
              if k not in ("assumptions", "template")}
    template_name = (strategy.params or {}).get("template")
    meta = TEMPLATES.get(template_name) if template_name else None
    return {
        "strategy": {"id": strategy.id, "name": strategy.name, "version": strategy.version},
        "run": {
            "market": backtest.market,
            "code": backtest.code,
            "count": backtest.count,
            "created_at": backtest.created_at,
        },
        "report": backtest.result or {},
        "params": params,
        "assumptions": dict((strategy.params or {}).get("assumptions") or {}),
        # 解释里用到的参考线也当成"报告口径"的一部分显式声明，不散落在文案里
        "thresholds": {"min_trades": 20, "min_bars": 120, "max_drawdown_pct": 20},
        "template": {
            "name": template_name,
            "label": meta.label if meta else "",
            "params": ({k: {"label": v.get("label", k), "min": v.get("min"),
                            "max": v.get("max"), "default": v.get("default")}
                        for k, v in meta.params.items()} if meta else {}),
        },
    }


def _dig(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


def _numeric_values(env: dict[str, Any]) -> list[float]:
    """报告里所有数值（含需要时把字符串里的数字算进来）。"""
    values: list[float] = []

    def walk(obj: Any, path: str) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            values.append(float(obj))
            return
        if isinstance(obj, str):
            if path.startswith(_TEXT_NUM_PATHS):
                for token in _NUM_RE.findall(obj):
                    values.append(float(token))
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk(v, f"{path}{k}.")
            return
        if isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{path}{i}.")

    walk(env, "")
    return values


def verify_numbers(explanation: BacktestExplanation, env: dict[str, Any]) -> NumberVerification:
    """把解释文本里出现的每个数字回报告核对（允许末位四舍五入）。"""
    texts: list[str] = [p.text for p in explanation.metrics]
    texts += [p.text for p in explanation.sample]
    texts += [p.detail for p in explanation.overfitting]
    texts += [p.text for p in explanation.failure_conditions]
    texts += list(explanation.limits)
    haystack = "\n".join(texts)
    values = _numeric_values(env)

    total = 0
    verified = 0
    unverified: list[str] = []
    for match in _NUM_RE.finditer(haystack):
        token = match.group(0)
        total += 1
        num = float(token)
        decimals = len(token.split(".")[1]) if "." in token else 0
        tol = 0.5 * (10 ** -decimals) + 1e-9
        if any(abs(v - num) <= tol for v in values):
            verified += 1
        else:
            # 同一个数字可能出现多次，只记一次
            if token not in unverified:
                unverified.append(token)
    return NumberVerification(total=total, verified=verified,
                              unverified=unverified, passed=not unverified)


def _pct(value: Any) -> str:
    return f"{float(value):.2f}%"


def _num(value: Any) -> str:
    v = float(value)
    return f"{v:.2f}" if v != int(v) else f"{int(v)}"


def build_explanation(strategy: Strategy, backtest: StrategyBacktest) -> BacktestExplanation:
    env = build_envelope(strategy, backtest)
    report = env["report"]
    run = env["run"]
    params = env["params"]
    assumptions = env["assumptions"]
    tmeta = env["template"]
    usable = bool(report) and "error" not in report
    now = __import__("datetime").datetime.now().isoformat(timespec="seconds")

    points_metrics: list[ExplainPoint] = []
    checks: list[ExplainCheck] = []
    failure: list[ExplainPoint] = []
    limits: list[str] = [
        "没有做样本外验证：下面的指标全部来自同一段历史，不能当作未来收益的证据。",
        "没有做参数敏感性扫描：换一个参数会怎样，这份报告回答不了。",
        "六项回测假设只是记录在策略上，执行时并没有按它们约束（初始资金/手续费按运行参数重设）。",
    ]
    market_source = str(report.get("market_source") or "")
    if market_source == "offline_sample":
        # PA-02：断网可以跑，但结果必须标明"这是随包样例行情"，否则等于拿演示数据冒充实盘
        limits.append("本次回测用的是随包内置样例行情（不是真实行情）："
                      "它只能证明这条链路能跑通，不能当作这只标的的历史结论。")

    if not usable:
        reason = str(report.get("error") or "这次回测没有产物（行情不可用或代码加载失败）")
        points_metrics.append(ExplainPoint(
            key="no_report", text=f"没有可解释的回测结果：{reason}", refs=["report.error"]))
        explanation = BacktestExplanation(
            strategy_id=strategy.id, backtest_id=backtest.id, generated_at=now,
            has_report=False, market_source=market_source,
            metrics=points_metrics, limits=limits)
        explanation.verification = verify_numbers(explanation, env)
        return explanation

    # ---- 指标：只搬报告里的数，不做派生 ----
    if "return_pct" in report:
        points_metrics.append(ExplainPoint(
            key="return_pct",
            text=f"总收益 {_pct(report['return_pct'])}（初始资金 {_num(report.get('initial_cash', 0))}，"
                 f"期末 {_num(report.get('final_value', 0))}）",
            refs=["report.return_pct", "report.initial_cash", "report.final_value"]))
    if "max_drawdown_pct" in report:
        points_metrics.append(ExplainPoint(
            key="max_drawdown_pct",
            text=f"期间最大回撤 {_pct(report['max_drawdown_pct'])}：从净值高点跌下去最深的那一段",
            refs=["report.max_drawdown_pct"]))
    trades = report.get("trades") or {}
    if "total" in trades:
        if trades.get("total"):
            breakeven = int(trades["total"]) - int(trades.get("won", 0)) - int(trades.get("lost", 0))
            tail = "（差额按平局计，报告未单列）" if breakeven > 0 else ""
            points_metrics.append(ExplainPoint(
                key="trades",
                text=(f"成交 {_num(trades['total'])} 笔：盈利 {_num(trades.get('won', 0))} 笔、"
                      f"亏损 {_num(trades.get('lost', 0))} 笔，胜率 {_pct(trades.get('win_rate', 0))}{tail}"),
                refs=["report.trades.total", "report.trades.won",
                      "report.trades.lost", "report.trades.win_rate"]))
        else:
            points_metrics.append(ExplainPoint(
                key="trades",
                text=(f"成交 {_num(trades['total'])} 笔：这段行情里策略一次都没动手，"
                      f"胜率字段显示 {_pct(trades.get('win_rate', 0))} 但没有成交支撑，"
                      "不能当成「零胜率」读"),
                refs=["report.trades.total", "report.trades.win_rate"]))
    extended = (("annualized_return", "年化收益"), ("sharpe_ratio", "夏普比率"),
                ("calmar_ratio", "卡玛比率"), ("profit_loss_ratio", "盈亏比"),
                ("max_consecutive_losses", "最多连亏"))
    equity = report.get("equity_curve") or []
    if len(equity) < 2 and any(k in report for k in
                               ("annualized_return", "sharpe_ratio", "calmar_ratio",
                                "profit_loss_ratio", "max_consecutive_losses")):
        # 引擎在净值曲线不足两点时把这几项回 None：那是**没算出来**，不是"业绩为 0"
        present = [f"report.{k}" for k in ("annualized_return", "sharpe_ratio", "calmar_ratio",
                                           "profit_loss_ratio", "max_consecutive_losses")
                   if k in report]
        points_metrics.append(ExplainPoint(
            key="extended_unavailable",
            text=("报告没有算出年化收益、夏普、卡玛：净值曲线不足两点，这几项返回 null，"
                  "不能当成绩读"),
            refs=present))
    else:
        for key, label in extended:
            if key in report and report[key] is not None:
                if key == "annualized_return":
                    text = f"{label} {_pct(report[key])}"
                elif key == "max_consecutive_losses":
                    text = f"{label} {_num(report[key])} 笔"
                else:
                    text = f"{label} {_num(report[key])}"
                points_metrics.append(ExplainPoint(key=key, text=text, refs=[f"report.{key}"]))

    # ---- 样本区间：这几项不来自指标，来自这次运行记录与假设 ----
    sample: list[ExplainPoint] = [
        ExplainPoint(key="market",
                     text=f"市场 {run['market']} · 标的 {run['code']}",
                     refs=["run.market", "run.code"]),
        ExplainPoint(key="created_at", text=f"运行时间 {run['created_at']}",
                     refs=["run.created_at"]),
    ]
    if report.get("bars") is not None:
        sample.insert(1, ExplainPoint(
            key="bars",
            text=f"K 线 {_num(run['count'])} 根（实际用于计算 {_num(report['bars'])} 根）",
            refs=["run.count", "report.bars"]))
    for key, value in assumptions.items():
        if value:
            label = _ASSUMPTION_LABELS.get(key, key)
            sample.append(ExplainPoint(
                key=f"assumption.{key}", text=f"假设 · {label}：{value}",
                refs=[f"assumptions.{key}"]))

    # ---- 过拟合：每条都要有报告里的证据数，判不了就说判不了 ----
    th = env["thresholds"]
    min_trades = th["min_trades"]
    min_bars = th["min_bars"]
    dd_line = th["max_drawdown_pct"]
    total_trades = trades.get("total")
    if total_trades is not None:
        if total_trades and total_trades < min_trades:
            checks.append(ExplainCheck(
                key="few_trades", label="成交笔数", verdict="warn",
                detail=f"只有 {_num(total_trades)} 笔成交（参考线 {_num(min_trades)} 笔），胜率和盈亏比的统计意义不足",
                refs=["report.trades.total", "thresholds.min_trades"]))
        elif total_trades:
            checks.append(ExplainCheck(
                key="few_trades", label="成交笔数", verdict="ok",
                detail=f"成交 {_num(total_trades)} 笔，达到 {_num(min_trades)} 笔的参考线",
                refs=["report.trades.total", "thresholds.min_trades"]))
        else:
            checks.append(ExplainCheck(
                key="few_trades", label="成交笔数", verdict="unknown",
                detail=f"成交 {_num(total_trades)} 笔，样本内没有成交，无法判断",
                refs=["report.trades.total"]))
    bars = report.get("bars")
    if bars is not None:
        checks.append(ExplainCheck(
            key="sample_length", label="样本长度", verdict="warn" if bars < min_bars else "ok",
            detail=(f"样本 {_num(bars)} 根 K 线，短于 {_num(min_bars)} 根的参考线，一段行情里的结论容易是巧合"
                    if bars < min_bars else f"样本 {_num(bars)} 根 K 线，达到 {_num(min_bars)} 根的参考线"),
            refs=["report.bars", "thresholds.min_bars"]))

    tparams = tmeta.get("params") or {}
    edge_hits: list[str] = []
    for key, value in params.items():
        spec = tparams.get(key) or {}
        for edge in ("min", "max"):
            bound = spec.get(edge)
            if bound is None:
                continue
            if abs(float(value) - float(bound)) < 1e-9:
                edge_hits.append(f"{spec.get('label', key)}={self_num(value)} 贴{ '下界' if edge == 'min' else '上界'} {self_num(bound)}")
    if edge_hits:
        checks.append(ExplainCheck(
            key="param_edge", label="参数位置", verdict="warn",
            detail="参数贴着模板边界：" + "；".join(edge_hits) + "，真实行情下信号会明显变稀疏",
            refs=[f"template.params.{k}.{e}" for k in params for e in ("min", "max")]))
    elif tparams:
        checks.append(ExplainCheck(
            key="param_edge", label="参数位置", verdict="ok",
            detail="参数都落在模板声明的区间内部，没有贴边",
            refs=[]))

    dd = report.get("max_drawdown_pct")
    if dd is not None:
        checks.append(ExplainCheck(
            key="drawdown", label="回撤水平", verdict="warn" if dd >= dd_line else "ok",
            detail=(f"最大回撤 {_pct(dd)}，超过 {_pct(dd_line)} 的参考线，持仓过程中的心理与资金压力都很大"
                    if dd >= dd_line else f"最大回撤 {_pct(dd)}，低于 {_pct(dd_line)} 的参考线"),
            refs=["report.max_drawdown_pct", "thresholds.max_drawdown_pct"]))
    checks.append(ExplainCheck(
        key="out_of_sample", label="样本外", verdict="unknown",
        detail="没有样本外数据，无法判断这份报告是规律还是拟合出来的巧合", refs=[]))

    # ---- 失效条件：用本次报告的数当坐标，不编阈值 ----
    if total_trades:
        failure.append(ExplainPoint(
            key="trades_drop",
            text=f"成交笔数掉到本次 {_num(total_trades)} 笔以下相当长一段时间，说明信号变稀疏，胜率数字不再可读",
            refs=["report.trades.total"]))
    if dd is not None:
        failure.append(ExplainPoint(
            key="drawdown_break",
            text=f"滚动最大回撤超过本次 {_pct(dd)}，说明这次的收益已经抵不过波动，策略进入衰减",
            refs=["report.max_drawdown_pct"]))
    if run.get("count") is not None:
        failure.append(ExplainPoint(
            key="sample_shift",
            text=f"换一段样本（本次 {_num(run['count'])} 根 K 线之外）后结论不成立：这份报告只对这段行情负责",
            refs=["run.count"]))
    if "win_rate" in trades and trades.get("total"):
        failure.append(ExplainPoint(
            key="win_rate",
            text=f"胜率长期低于本次 {_pct(trades['win_rate'])}，且盈亏比没有同步抬高，策略就进入衰减",
            refs=["report.trades.win_rate"]))

    explanation = BacktestExplanation(
        strategy_id=strategy.id, backtest_id=backtest.id, generated_at=now,
        has_report=True, market_source=market_source, metrics=points_metrics, sample=sample,
        overfitting=checks, failure_conditions=failure, limits=limits)
    explanation.verification = verify_numbers(explanation, env)
    return explanation


def self_num(value: Any) -> str:
    """模板参数值（可能 int/float）的稳定显示。"""
    v = float(value)
    return f"{int(v)}" if v == int(v) else f"{v}"
