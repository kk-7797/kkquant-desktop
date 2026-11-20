"""策略资金分配配置（方案 4.5.7）。

4 种分配策略：
- equal（等权）：每个策略分配相同资金
- sharpe（按历史夏普加权）：夏普越高分越多
- risk_parity（风险平价）：每个策略贡献相同风险
- fixed（手动固定）：用户指定每个策略的资金上限

单个策略下单金额 = min(策略申请金额, 分配给该策略的剩余额度, 账户级风控上限)
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["AllocationService", "AllocationConfig", "AllocationMethod"]

AllocationMethod = str  # "equal" / "sharpe" / "risk_parity" / "fixed"


@dataclass
class StrategyAllocation:
    strategy_id: str
    method: AllocationMethod = "equal"
    fixed_capital: float = 0.0       # fixed 模式下的固定资金上限
    weight: float = 1.0              # 权重（equal/sharpe/risk_parity 用）
    used_capital: float = 0.0        # 已用资金（当日）


@dataclass
class AllocationConfig:
    total_capital: float = 1_000_000.0
    default_method: AllocationMethod = "equal"
    strategies: dict[str, StrategyAllocation] = field(default_factory=dict)


class AllocationService:
    """策略资金分配服务。配置存 JSON。"""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path
        self.config = AllocationConfig()
        self._load()

    def _load(self) -> None:
        if not self.config_path.exists():
            return
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            self.config.total_capital = data.get("total_capital", 1_000_000.0)
            self.config.default_method = data.get("default_method", "equal")
            for sid, sa in data.get("strategies", {}).items():
                self.config.strategies[sid] = StrategyAllocation(**sa)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("资金分配配置加载失败：%s", exc)

    def _save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "total_capital": self.config.total_capital,
            "default_method": self.config.default_method,
            "strategies": {sid: asdict(sa)
                           for sid, sa in self.config.strategies.items()},
        }
        self.config_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def set_strategy_allocation(self, strategy_id: str,
                                method: AllocationMethod,
                                fixed_capital: float = 0.0,
                                weight: float = 1.0) -> StrategyAllocation:
        sa = StrategyAllocation(
            strategy_id=strategy_id, method=method,
            fixed_capital=fixed_capital, weight=weight)
        self.config.strategies[strategy_id] = sa
        self._save()
        return sa

    def get_allocation(self, strategy_id: str) -> StrategyAllocation | None:
        return self.config.strategies.get(strategy_id)

    def get_available_capital(self, strategy_id: str) -> float:
        """计算该策略当前可用资金。"""
        sa = self.config.strategies.get(strategy_id)
        if sa is None:
            return self.config.total_capital

        if sa.method == "fixed":
            return max(0.0, sa.fixed_capital - sa.used_capital)

        # equal / sharpe / risk_parity：按权重分配总资金
        total_weight = sum(s.weight for s in self.config.strategies.values()
                           if s.method == sa.method)
        if total_weight <= 0:
            return self.config.total_capital
        share = self.config.total_capital * (sa.weight / total_weight)
        return max(0.0, share - sa.used_capital)

    def record_usage(self, strategy_id: str, amount: float) -> None:
        sa = self.config.strategies.get(strategy_id)
        if sa:
            sa.used_capital += amount
            self._save()

    def reset_daily_usage(self) -> None:
        """每日重置已用资金。"""
        for sa in self.config.strategies.values():
            sa.used_capital = 0.0
        self._save()

    def summary(self) -> dict[str, Any]:
        return {
            "total_capital": self.config.total_capital,
            "default_method": self.config.default_method,
            "strategies": {
                sid: {
                    "method": sa.method,
                    "fixed_capital": sa.fixed_capital,
                    "weight": sa.weight,
                    "used_capital": sa.used_capital,
                    "available": self.get_available_capital(sid),
                }
                for sid, sa in self.config.strategies.items()
            },
        }
