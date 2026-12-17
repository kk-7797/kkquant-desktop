"""因子定义（P2 研究工具链）：内置因子是一段纯函数，输入 K 线输出与 bar 对齐的序列。

设计纪律：

* **与 bar 一一对齐**：返回的 ``list[float | None]`` 与输入 bars 等长，``None`` 表示该 bar
  算不出（训练窗不足），下游 IC / 分层计算必须跳过 ``None``，不许补 0；
* **只用当根及之前的数据**：因子在 bar[i] 的值只能用到 close[:i+1]，杜绝前视偏差——
  这是回测可信的前提，和内核「回测与实盘同一语义」一致；
* **失败显性**：参数不合法（周期 ≤ 0、bars 不足）通过 :class:`FactorSpec` 的校验返回原因，
  不静默产出一串 0。

自定义因子走 :func:`register`，但**不开放给 LLM / 用户代码**：项目里策略代码有沙箱，
因子若允许任意函数注入等于开了一个无沙箱的执行口。此处 register 仅供内核内置扩展。
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "FactorSpec", "FACTORS", "factor_names", "get_factor", "register",
    "factor_momentum", "factor_reversal", "factor_volatility", "factor_volume_ratio",
]


@dataclass(frozen=True)
class FactorSpec:
    """一个内置因子的规格。

    ``fn(bars, **params) -> list[float | None]``；``min_bars`` 是算出一根有效值所需的
    最小 bar 数（不到就整段 ``not_meaningful``，别拿半截数据出 IC）。
    """

    name: str
    label: str
    fn: Callable[[Sequence[dict[str, Any]], dict[str, Any]], list[float | None]]
    min_bars: int = 5
    default_params: dict[str, Any] = field(default_factory=dict)
    description: str = ""

    def validate(self, bars: Sequence[dict[str, Any]], params: dict[str, Any]) -> str | None:
        """返回不可计算的原因；``None`` 表示可以算。"""
        if len(bars) < self.min_bars:
            return f"样本不足：{self.name} 至少需要 {self.min_bars} 根 K 线，当前 {len(bars)} 根"
        merged = {**self.default_params, **params}
        window = merged.get("window")
        if window is not None and (isinstance(window, bool) or not isinstance(window, int) or window <= 0):
            return f"参数 window 必须是正整数，收到 {window!r}"
        return None

    def compute(self, bars: Sequence[dict[str, Any]], params: dict[str, Any] | None = None) -> list[float | None]:
        merged = {**self.default_params, **(params or {})}
        return self.fn(bars, merged)


def _closes(bars: Sequence[dict[str, Any]]) -> list[float | None]:
    out: list[float | None] = []
    for bar in bars:
        value = bar.get("close")
        if value is None:
            out.append(None)
            continue
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            out.append(None)
    return out


def factor_momentum(bars: Sequence[dict[str, Any]], params: dict[str, Any]) -> list[float | None]:
    """动量：``close[i] / close[i-window] - 1``。``window`` 默认 20。"""
    window = int(params.get("window") or 20)
    closes = _closes(bars)
    out: list[float | None] = [None] * len(bars)
    for i in range(window, len(bars)):
        base, now = closes[i - window], closes[i]
        if base is None or now is None or base <= 0:
            continue
        out[i] = now / base - 1.0
    return out


def factor_reversal(bars: Sequence[dict[str, Any]], params: dict[str, Any]) -> list[float | None]:
    """短期反转：动量的相反数（``-momentum``），窗口默认 5。"""
    window = int(params.get("window") or 5)
    return [-v if v is not None else None
            for v in factor_momentum(bars, {"window": window})]


def factor_volatility(bars: Sequence[dict[str, Any]], params: dict[str, Any]) -> list[float | None]:
    """已实现波动率：过去 ``window`` 根收益率的标准差（样本std，ddof=1）。"""
    window = int(params.get("window") or 20)
    closes = _closes(bars)
    out: list[float | None] = [None] * len(bars)
    for i in range(window, len(bars)):
        rets: list[float] = []
        valid = True
        for j in range(i - window + 1, i + 1):
            prev, cur = closes[j - 1], closes[j]
            if prev is None or cur is None or prev <= 0:
                valid = False
                break
            rets.append(cur / prev - 1.0)
        if not valid or len(rets) < 2:
            continue
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        out[i] = var ** 0.5
    return out


def factor_volume_ratio(bars: Sequence[dict[str, Any]], params: dict[str, Any]) -> list[float | None]:
    """量比：当日成交量 / 过去 ``window`` 根均量。只描述量能，不含价格方向。"""
    window = int(params.get("window") or 20)
    out: list[float | None] = [None] * len(bars)
    for i in range(window, len(bars)):
        volumes: list[float] = []
        valid = True
        for j in range(i - window, i + 1):
            raw = bars[j].get("volume")
            try:
                volumes.append(float(raw))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                valid = False
                break
        if not valid:
            continue
        avg = sum(volumes[:-1]) / window
        if avg <= 0:
            continue
        out[i] = volumes[-1] / avg
    return out


FACTORS: dict[str, FactorSpec] = {
    "momentum": FactorSpec(
        "momentum", "动量", factor_momentum, min_bars=21,
        default_params={"window": 20}, description="过去 20 根累计涨幅，趋势延续信号"),
    "reversal": FactorSpec(
        "reversal", "反转", factor_reversal, min_bars=6,
        default_params={"window": 5}, description="过去 5 根涨幅的相反数，短期回归信号"),
    "volatility": FactorSpec(
        "volatility", "波动率", factor_volatility, min_bars=21,
        default_params={"window": 20}, description="过去 20 根收益率标准差，风险/拥挤度代理"),
    "volume_ratio": FactorSpec(
        "volume_ratio", "量比", factor_volume_ratio, min_bars=21,
        default_params={"window": 20}, description="当日量 / 过去 20 根均量，量能异动代理"),
}


def factor_names() -> list[str]:
    """内置因子清单（保留注册顺序，不排序）。"""
    return list(FACTORS)


def get_factor(name: str) -> FactorSpec | None:
    return FACTORS.get(name)


def register(spec: FactorSpec) -> None:
    """注册内置因子（仅供内核扩展，不开放给用户代码 / LLM）。"""
    if spec.name in FACTORS:
        raise ValueError(f"因子已存在：{spec.name}")
    FACTORS[spec.name] = spec
