"""把「未来大跌风险分」翻译成可执行的风控动作（仓位建议 + 预警级别）。

为什么单独一层
--------------
风险模型只输出一个概率（未来 H 日内回撤超 thr 的概率）。概率本身**不可执行**——
业务需要的是「现在该持有几成仓」「要不要弹一条告警」。这一层做翻译，并且
**把每条建议的证据强度显式标注出来**，避免把外推当成已验证结论。

证据来源（scripts/backtest_risk.py，32 只标的合并，11 折样本外，含 0.03% 成本）
------------------------------------------------------------------------------
- 样本外 AUC = **0.6118**；预测风险分 5 档 → 实际大跌率**严格单调**
  12.41% → 20.34% → 23.93% → 26.92% → **32.43%**（跨度 20pp）
- 时序降仓（prob[t-1] 决定 pos[t]，高风险时降为 0 仓，触发分位 q=80%）：
  回撤改善 **+5.39pp，t=3.68，23/32 只胜出** → 统计显著（13 只池时 t=3.45，扩池后巩固）
- 超额收益 -1.06pp（t=-0.16）、夏普改善 +0.31pp（t=0.06）→ **均不显著**
  即：降仓确实压住了回撤，但**没有带来超额收益**
- q=90%（只在极端时降仓）失效（-0.03pp）→ 效果依赖触发频率，不能太保守

由上述实证得出映射原则
----------------------
1. level>=5（概率 ≥ 训练期 q80 分位，**即回测实际触发的档位**）→ 明显减仓。
   回测里是降到 **0 仓**；线上给 0.5/0.3 是**更温和**的取法，因为回测是
   单标的等权时序，真实组合减仓还有冲击成本与再平衡摩擦。
2. level<=3 → 不动。回测中这些区间从未触发，没有证据支持任何动作。
3. level=4 → 轻微减仓，属**外推**（回测只有二元的 0/1 仓位，没有中间档证据），
   `evidence` 字段显式标 "extrapolated"，前端与 API 都要如实呈现。
4. 本模块**不输出买卖方向**。方向预测经 4 种结构 × 2 种模型 × 26 只标的验证无
   可泛化 edge，任何方向性建议都是无依据的。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "PositionAdvice", "RISK_POLICY", "position_advice",
    "alert_level", "risk_alert_message", "DEFAULT_ALERT_MIN_LEVEL",
]


@dataclass(frozen=True)
class PositionAdvice:
    """一条仓位建议（可直接 JSON 序列化给前端）。"""

    risk_level: int
    risk_prob: float
    # 相对「基准仓位」的乘数，1.0 = 不动
    multiplier: float
    # 相对基准仓位的百分比（base_pct * multiplier）
    position_pct: float
    action: str            # 维持 / 观察 / 小幅减仓 / 明显减仓 / 大幅减仓
    alert_level: str       # none / P2 / P1 / P0，供价格预警规则消费
    evidence: str          # backtested / extrapolated / none
    reason: str            # 人话解释
    caveat: str            # 局限（必填，不为空）


# level -> (multiplier, action, alert_level, evidence, reason)
RISK_POLICY: dict[int, tuple[float, str, str, str, str]] = {
    1: (1.00, "维持", "none", "backtested",
        "风险处于训练期最低 20% 区间，回测中该区间从未触发减仓"),
    2: (1.00, "维持", "none", "backtested",
        "风险偏低，回测中该区间未触发减仓"),
    3: (1.00, "维持", "none", "backtested",
        "风险中性，回测中该区间未触发减仓"),
    4: (0.85, "小幅减仓", "P2", "extrapolated",
        "风险高于中位数但未达回测触发档；此档为外推，回测只有二元仓位证据"),
    5: (0.50, "明显减仓", "P1", "backtested",
        "概率已达训练期 q80 分位——即回测中实际触发降仓的档位"
        "（回测为降至 0 仓，此处取 0.5 为温和版）"),
    6: (0.30, "大幅减仓", "P0", "backtested",
        "概率进入训练期最高 10% 区间，回测中该区间降仓对回撤改善贡献最大"),
}

_CAVEAT = (
    "仅降低回撤、不产生超额收益：32 只标的合并回撤改善 +5.39pp(t=3.68, 23/32 胜出)，"
    "但超额收益 -1.06pp(t=-0.16)、夏普 +0.31pp(t=0.06) 均不显著；"
    "且效果依赖触发频率（q=90% 过保守时失效）。模型 AUC≈0.61，属弱信号。"
)

# 触发预警的最低风险等级（= RISK_POLICY 中首个 alert_level != none 的档）
DEFAULT_ALERT_MIN_LEVEL = 4


def position_advice(
    risk_prob: float,
    risk_level: int,
    *,
    base_pct: float = 100.0,
    horizon: int | None = None,
    thr: float | None = None,
) -> dict[str, Any]:
    """风险分 → 仓位建议。

    参数
    ----
    risk_prob / risk_level : ``LGBRiskPredictor.predict_risk`` 的输出。
    base_pct : 该标的在无风险预警时的基准仓位百分比（默认 100 = 满仓）。
    horizon / thr : 仅用于生成人话说明，可为空。
    """
    lv = int(risk_level)
    if lv not in RISK_POLICY:
        lv = min(RISK_POLICY, key=lambda k: abs(k - lv))
    mult, action, alert, evidence, reason = RISK_POLICY[lv]
    prob = float(risk_prob)

    scope = ""
    if horizon and thr is not None:
        scope = f"未来 {horizon} 个交易日内回撤超 {thr:.0%} 的概率 {prob:.1%}；"

    advice = PositionAdvice(
        risk_level=lv,
        risk_prob=round(prob, 4),
        multiplier=mult,
        position_pct=round(float(base_pct) * mult, 2),
        action=action,
        alert_level=alert,
        evidence=evidence,
        reason=scope + reason,
        caveat=_CAVEAT,
    )
    return {
        "position_multiplier": advice.multiplier,
        "position_pct": advice.position_pct,
        "position_action": advice.action,
        "position_base_pct": round(float(base_pct), 2),
        "alert_level": advice.alert_level,
        "evidence": advice.evidence,
        "advice_reason": advice.reason,
        "advice_caveat": advice.caveat,
    }


def alert_level(risk_level: int, min_level: int = DEFAULT_ALERT_MIN_LEVEL) -> str | None:
    """风险等级 → 告警级别；未达阈值返回 None（不告警）。"""
    lv = int(risk_level)
    if lv < min_level or lv not in RISK_POLICY:
        return None
    return RISK_POLICY[lv][2]


def risk_alert_message(
    symbol: str,
    risk_prob: float,
    risk_level: int,
    risk_label: str,
    *,
    horizon: int = 10,
    thr: float = 0.05,
) -> str:
    """生成可直接入库/推送的告警文案。"""
    return (f"{symbol} AI 风险预警：未来 {horizon} 个交易日内回撤超 {thr:.0%} 的概率 "
            f"{risk_prob:.1%}（等级 {risk_level}·{risk_label}），建议"
            f"{RISK_POLICY.get(int(risk_level), (1.0, '维持'))[1]}")
