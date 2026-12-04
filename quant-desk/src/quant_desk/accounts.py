"""多账户管理（方案 4.9）。

guling-trader 底层支持 switch_account(slot)，本层封装：
- 账户元数据持久化（名称/券商/账号/slot/启用状态）
- 当前账户追踪
- 切换前约束检查（在飞委托、待确认建议）
- 信任等级账户级独立
- 紧急处置只作用于当前账户
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .fees import FeeProfile

logger = logging.getLogger(__name__)

__all__ = ["AccountService", "Account", "SwitchBlockedError"]


@dataclass
class Account:
    slot: int                        # guling-trader 账户序号（从 1 开始）
    name: str = ""
    broker: str = ""
    account_no: str = ""
    enabled: bool = True
    # 该账户的分配资金（元）：新建账户时填的初始额度；启动策略时默认带出，
    # 也可在启动弹窗里逐次改。0 表示"未分配"。
    capital: float = 0.0
    # 交易费用口径：不同券商/资金账户费率不同，信号台账与模拟盘都按这里的口径算。
    # 默认沿用系统此前的账本口径：佣金万三、最低 5 元、印花税千一（卖出）、
    # 过户费十万分之一（双边）；用户可在账户编辑里改成自己券商的真实费率。
    commission_rate: float = 0.0003
    min_commission: float = 5.0
    stamp_duty_rate: float = 0.001
    transfer_fee_rate: float = 0.00001

    def fee_profile(self) -> FeeProfile:
        return FeeProfile(
            commission_rate=self.commission_rate,
            min_commission=self.min_commission,
            stamp_duty_rate=self.stamp_duty_rate,
            transfer_fee_rate=self.transfer_fee_rate,
        ).normalized()


@dataclass
class AccountState:
    accounts: list[Account] = field(default_factory=list)
    current_slot: int = 1


class SwitchBlockedError(RuntimeError):
    """切换被阻止（有在飞委托或待确认建议）。"""


class AccountService:
    """多账户管理服务。账户配置存 JSON，当前账户状态内存持有。"""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path
        self.state = AccountState()
        self._load()

    def _load(self) -> None:
        if not self.config_path.exists():
            return
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            self.state.accounts = [Account(**a) for a in data.get("accounts", [])]
            self.state.current_slot = int(data.get("current_slot", 1))
        except Exception as exc:
            logger.warning("账户配置加载失败：%s", exc)

    def _save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "accounts": [asdict(a) for a in self.state.accounts],
            "current_slot": self.state.current_slot,
        }
        self.config_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- CRUD ---------------------------------------------------------------

    def list(self) -> list[Account]:
        return list(self.state.accounts)

    def has_live_account(self) -> bool:
        """是否存在真正绑定过的实盘账户（启用且填了账号）。

        「配置过实盘账户」不能用 ``list()`` 判空：新建账户默认 enabled、
        account_no 为空（只是个占位），单机纯模拟的用户也会有一条。拿它当
        "期望受控端在线"的依据，会让没装 guling-trader 的机器永久命中
        P0「受控端 离线」——2026-11-13 起那 89 条告警正是这么攒出来的。
        """
        return any(a.enabled and a.account_no.strip() for a in self.state.accounts)

    def get(self, slot: int) -> Account | None:
        for a in self.state.accounts:
            if a.slot == slot:
                return a
        return None

    def add(self, account: Account) -> Account:
        existing = self.get(account.slot)
        if existing:
            raise ValueError(f"账户 slot {account.slot} 已存在")
        self.state.accounts.append(account)
        if len(self.state.accounts) == 1:
            # 第一个账户自动成为当前账户（原实现 append 后判空，永远不成立）
            self.state.current_slot = account.slot
        self._save()
        return account

    def update(self, slot: int, **fields) -> Account | None:
        account = self.get(slot)
        if account is None:
            return None
        fee_fields = {"commission_rate", "min_commission",
                      "stamp_duty_rate", "transfer_fee_rate"}
        for k, v in fields.items():
            if not hasattr(account, k):
                continue
            if k in fee_fields:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    continue
                if k == "min_commission":
                    v = max(0.0, v)
                elif v < 0 or v > 0.01:
                    # 负费率或超过 1% 视为填错：跳过，保留原值，不能清零当免费
                    continue
            setattr(account, k, v)
        self._save()
        return account

    def delete(self, slot: int) -> bool:
        before = len(self.state.accounts)
        self.state.accounts = [a for a in self.state.accounts if a.slot != slot]
        deleted = len(self.state.accounts) < before
        if deleted and self.state.current_slot == slot:
            enabled = [a for a in self.state.accounts if a.enabled]
            self.state.current_slot = enabled[0].slot if enabled else (
                self.state.accounts[0].slot if self.state.accounts else 1)
        self._save()
        return deleted

    @property
    def current(self) -> Account | None:
        return self.get(self.state.current_slot)

    async def switch(self, slot: int, trader, advice_service) -> dict[str, Any]:
        """切换当前账户。

        切换前检查：
        1. 目标账户存在且启用
        2. 当前账户无在飞委托
        3. 当前账户无 proposed 状态的待确认建议

        通过后调用 guling-trader 的 switch_account。
        """
        target = self.get(slot)
        if target is None:
            raise SwitchBlockedError(f"账户 slot {slot} 不存在")
        if not target.enabled:
            raise SwitchBlockedError(f"账户 {target.name} 已停用")
        if slot == self.state.current_slot:
            return {"switched": False, "reason": "已是当前账户",
                    "current_slot": slot}

        # 检查在飞委托
        try:
            orders_result = await trader.orders_active()
            orders = orders_result.data if isinstance(
                orders_result.data, list) else []
            if orders:
                raise SwitchBlockedError(
                    f"当前账户有 {len(orders)} 笔在飞委托，请先撤单再切换")
        except Exception:
            # 受控端离线时不阻塞切换（用户可能就是要切到能用的账户）
            logger.info("查询在飞委托失败，跳过检查")

        # 检查待确认建议
        pending = await advice_service.list(status="proposed")
        if pending:
            raise SwitchBlockedError(
                f"当前账户有 {len(pending)} 条待确认建议，请先处理再切换")

        # 调用底层切换
        result = await trader.switch_account(slot)
        if not result.ok:
            raise SwitchBlockedError(f"底层切换失败：{result.error}")

        self.state.current_slot = slot
        self._save()
        return {"switched": True, "current_slot": slot,
                "account": asdict(target)}
