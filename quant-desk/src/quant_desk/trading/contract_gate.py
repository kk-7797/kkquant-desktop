"""协议契约校验（ContractGate）。

每通道独立的契约规则校验，在 PreGate（通道可达）+ RiskGate（单笔风控）之后执行，
确保请求符合该通道协议的格式与能力契约。

校验项（按 spec 定义）：
1. 能力门控：请求的操作是否在 ``spec.capabilities`` 中
2. 幂等键格式：``idempotency_pattern``
3. 市场码合法性：``market_codes``
4. price/amount 类型：``price_type`` / ``amount_type``
5. 撤单入参完整性：``cancel_requires_security``
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from .specs import TradeChannelSpec


@dataclass
class ContractGateResult:
    """契约校验结果。"""

    ok: bool
    code: str
    """ok / not_supported / invalid_idempotency / invalid_market / invalid_price / invalid_amount / security_required"""
    message: str
    violations: list[str] = field(default_factory=list)
    """多条违规明细（ok=False 时非空）"""


_DECIMAL_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")


class ContractGate:
    """协议契约校验器（无状态，按 spec 校验）。"""

    def __init__(self, spec: TradeChannelSpec) -> None:
        self.spec = spec
        self._idem_re = re.compile(spec.idempotency_pattern)

    # ── 操作能力门控 ──────────────────────────────────────────

    def check_capability(self, operation: str) -> ContractGateResult:
        """校验操作是否在该通道的能力声明中。

        operation: buy / sell / cancel / modify / batch / ticket / query_balance ...
        """
        if operation in self.spec.capabilities:
            return ContractGateResult(ok=True, code="ok", message="")
        return ContractGateResult(
            ok=False,
            code="not_supported",
            message=f"通道 {self.spec.code} 不支持操作 '{operation}'，"
                    f"已声明能力: {sorted(self.spec.capabilities)}",
            violations=[f"capability_not_supported: {operation}"],
        )

    # ── 下单/撤单/改单 综合校验 ────────────────────────────────

    def check_order(
        self,
        *,
        operation: str,
        idempotency_key: str | None,
        market: str | None,
        code: str | None,
        price: Any,
        amount: Any,
    ) -> ContractGateResult:
        """下单（buy/sell）或改单（modify）的综合契约校验。"""
        violations: list[str] = []

        # 1. 能力门控
        cap = self.check_capability(operation)
        if not cap.ok:
            return cap

        # 2. 幂等键格式
        if operation in ("buy", "sell", "modify"):
            if not idempotency_key:
                violations.append("idempotency_key_missing")
            elif not self._idem_re.match(idempotency_key):
                violations.append(
                    f"idempotency_key_format_mismatch: pattern={self.spec.idempotency_pattern}"
                )

        # 3. 市场码
        if market is not None:
            valid_markets = set(self.spec.market_codes.values())
            if market not in valid_markets:
                violations.append(
                    f"invalid_market: {market} not in {sorted(valid_markets)}"
                )

        # 4. price 类型
        if price is not None and operation in ("buy", "sell", "modify"):
            price_err = self._check_price(price)
            if price_err:
                violations.append(price_err)

        # 5. amount 类型
        if amount is not None and operation in ("buy", "sell"):
            amount_err = self._check_amount(amount)
            if amount_err:
                violations.append(amount_err)

        if violations:
            primary = violations[0].split(":")[0]
            return ContractGateResult(
                ok=False,
                code=primary,
                message=f"通道 {self.spec.code} 契约校验失败: {'; '.join(violations)}",
                violations=violations,
            )
        return ContractGateResult(ok=True, code="ok", message="")

    def check_cancel(
        self,
        *,
        order_ref: str | None,
        security: dict[str, str] | None = None,
    ) -> ContractGateResult:
        """撤单契约校验。

        - FQGate：必带 ``security{market,code}`` + ``contractNumber``
        - guling：只需 ``entrust_no``
        """
        cap = self.check_capability("cancel")
        if not cap.ok:
            return cap

        violations: list[str] = []

        if not order_ref:
            violations.append("order_ref_missing")

        if self.spec.cancel_requires_security:
            if not security:
                violations.append("security_required: 该通道撤单必带 security{market,code}")
            elif not security.get("market") or not security.get("code"):
                violations.append("security_incomplete: security 必须包含 market 和 code")

        if violations:
            return ContractGateResult(
                ok=False,
                code=violations[0].split(":")[0],
                message=f"撤单契约校验失败: {'; '.join(violations)}",
                violations=violations,
            )
        return ContractGateResult(ok=True, code="ok", message="")

    # ── 类型校验（内部）──────────────────────────────────────

    def _check_price(self, price: Any) -> str | None:
        if self.spec.price_type == "string":
            # FQGate：必须是 ASCII 十进制字符串，禁浮点转换
            if isinstance(price, bool) or isinstance(price, float):
                return f"invalid_price: {self.spec.code} 要求 price 为字符串（ASCII 十进制），收到 {type(price).__name__}"
            if not isinstance(price, str):
                return f"invalid_price: {self.spec.code} 要求 price 为字符串，收到 {type(price).__name__}"
            if not _DECIMAL_RE.fullmatch(price):
                return f"invalid_price: price 含非 ASCII 十进制字符: {price!r}"
            try:
                dec = Decimal(price)
                if not dec.is_finite() or dec <= 0:
                    return f"invalid_price: price 必须是有限正数: {price!r}"
            except InvalidOperation:
                return f"invalid_price: price 不是合法十进制: {price!r}"
            return None
        else:
            # guling / qmt: float
            if isinstance(price, bool):
                return f"invalid_price: price 不能是 bool"
            if isinstance(price, (int, float)):
                if price <= 0:
                    return f"invalid_price: price 必须为正: {price}"
                return None
            if isinstance(price, str):
                try:
                    dec = Decimal(price)
                    if not dec.is_finite() or dec <= 0:
                        return f"invalid_price: price 必须是有限正数: {price!r}"
                    return None
                except InvalidOperation:
                    pass
            return f"invalid_price: {self.spec.code} 要求 price 为数值，收到 {type(price).__name__}"

    def _check_amount(self, amount: Any) -> str | None:
        if self.spec.amount_type == "string":
            # FQGate：字符串
            if isinstance(amount, bool) or isinstance(amount, float):
                return f"invalid_amount: {self.spec.code} 要求 amount 为字符串，收到 {type(amount).__name__}"
            if not isinstance(amount, str):
                return f"invalid_amount: {self.spec.code} 要求 amount 为字符串，收到 {type(amount).__name__}"
            if not _DECIMAL_RE.fullmatch(amount):
                return f"invalid_amount: amount 含非 ASCII 十进制字符: {amount!r}"
            try:
                dec = Decimal(amount)
                if not dec.is_finite() or dec <= 0:
                    return f"invalid_amount: amount 必须是有限正数: {amount!r}"
            except InvalidOperation:
                return f"invalid_amount: amount 不是合法十进制: {amount!r}"
            return None
        else:
            # guling / qmt: int
            if isinstance(amount, bool):
                return f"invalid_amount: amount 不能是 bool"
            if isinstance(amount, int):
                if amount <= 0:
                    return f"invalid_amount: amount 必须为正整数: {amount}"
                return None
            if isinstance(amount, str) and amount.isdigit():
                if int(amount) <= 0:
                    return f"invalid_amount: amount 必须为正整数: {amount}"
                return None
            return f"invalid_amount: {self.spec.code} 要求 amount 为整数，收到 {type(amount).__name__}"
