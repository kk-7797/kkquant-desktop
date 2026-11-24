"""账户「是否真的绑定过实盘」判定。

这块判定直接决定 system_degraded 的期望值：占位账户（新建时默认 enabled、
account_no 为空）被当成"配置过实盘账户"，会让没装 guling-trader 的机器
永久命中 P0「受控端 离线」。
"""
from __future__ import annotations

from pathlib import Path

from quant_desk.accounts import Account, AccountService


def _svc(tmp_path: Path) -> AccountService:
    return AccountService(tmp_path / "accounts.json")


def test_placeholder_account_is_not_live(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="测试", broker="同花顺", account_no=""))
    assert svc.list()                      # 配置里有账户
    assert svc.has_live_account() is False  # 但没有真正绑定


def test_bound_account_is_live(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="主账户", broker="同花顺",
                    account_no="88888888"))
    assert svc.has_live_account() is True


def test_disabled_bound_account_is_not_live(tmp_path: Path):
    svc = _svc(tmp_path)
    svc.add(Account(slot=1, name="主账户", broker="同花顺",
                    account_no="88888888", enabled=False))
    assert svc.has_live_account() is False
