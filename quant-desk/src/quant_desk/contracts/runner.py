"""运行器契约（S3 / B3）。"""
from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["LIVE_CHANNELS", "RunInstance"]

# 实盘通道白名单：兼容码 fqgate → KKTrade 本机网关（:17800）；guling 自 2.0.1 起停用
LIVE_CHANNELS = frozenset({"kktrade"})


@dataclass
class RunInstance:
    """一条策略运行实例。"""
    id: str
    strategy_id: str
    strategy_name: str
    mode: str                    # sim | live
    channel: str                 # sim: paper；live: fqgate | guling
    symbols: list[str] = field(default_factory=list)
    # user=用户手填；strategy=策略自带；auto=留空自动选股（每日开盘扫描）
    symbols_source: str = "user"
    capital: float = 100_000.0
    tick_interval: int = 60      # 交易时段 tick 间隔（秒）
    status: str = "running"      # running | stopped | error
    # 运行阶段：trading=盯盘，waiting_open=非交易时段等待开盘
    phase: str = ""
    next_open_at: str = ""
    last_error: str = ""
    tick_count: int = 0
    last_tick_at: str = ""
    created_at: str = ""
    stopped_at: str = ""
    owner_scope: str = "GUEST"
    owner_id: str = ""
    # 执行账户（本机 accounts 的 slot，0=未指定）：回答"策略跑在哪个账户"
    account_slot: int = 0
    positions: dict[str, int] = field(default_factory=dict)  # run 内跟踪持仓
    # 持仓元数据（成本价/最高价/建仓时间）：止损止盈与持仓超时规则要用
    position_meta: dict[str, dict] = field(default_factory=dict)
    # 策略级风控状态（日内额度/信号数/冷却期）：随 run 持久化，重启后不重置
    risk_state: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "strategyId": self.strategy_id,
            "strategyName": self.strategy_name,
            "mode": self.mode,
            "channel": self.channel,
            "symbols": self.symbols,
            "symbolsSource": self.symbols_source,
            "capital": self.capital,
            "tickInterval": self.tick_interval,
            "status": self.status,
            "phase": self.phase,
            "nextOpenAt": self.next_open_at,
            "lastError": self.last_error,
            "tickCount": self.tick_count,
            "lastTickAt": self.last_tick_at,
            "createdAt": self.created_at,
            "stoppedAt": self.stopped_at,
            "ownerScope": self.owner_scope,
            "ownerId": self.owner_id,
            "accountSlot": self.account_slot,
            "positions": self.positions,
            "positionMeta": self.position_meta,
        }
