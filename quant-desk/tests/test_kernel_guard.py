"""相位 0 · 确定性内核护栏冒烟套件。

用途：后续 Phase 1/2 的任何优化（provider 契约、共享行情面板、因子工具链、
agent 扩容）都必须先跑通本文件，确认五类内核不变量没被改动。这是"回滚验证器"，
不是已有测试的替代品——每个用例只锁**最关键的那一跳判据**，跑得快、依赖少、全离线。

五类不变量（对应 README「失败必须显性」与优化计划的护栏）：
1. 状态机：草稿不可启停，恢复实盘要信任≥L3 且未风控封禁，否则降级模拟。
2. fail-closed：没有 advice_id 的下单一律拒绝，且不伪装成成交。
3. 回环白名单：本机网关默认只监听 127.0.0.1 / localhost，外部域名受控。
4. 转实盘双门槛：模拟交易日不足就判不了，不补 0、不默认放行。
5. 回测撮合 + T+5 台账：逐笔成交被记录，结算未到期显示待结算而非 0。

一键跑：
    pytest -m kernel_guard -q
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

# --- 不变量 1：状态机 ----------------------------------------------------
from quant_desk.contracts.strategy import ControlCommand, StrategyControlError
from quant_desk.strategy import StrategyCreate, StrategyUpdate
from quant_desk.strategy.control import StrategyControlService
from quant_desk.strategy.store import StrategyStore


def _seed_strategy(store: StrategyStore, *, status: str = "live") -> str:
    """用 store 的真实写入路径造一条策略，避免绕过 schema。"""
    s = store.create(StrategyCreate(name="kernel-guard", code="x = 1", explanation="护栏"),
                     owner_scope="GUEST", owner_id="")
    store.update(s.id, StrategyUpdate(status=status))
    return s.id


@pytest.mark.kernel_guard
def test_invariant_1_state_machine(tmp_path):
    """草稿态不允许 STOP；实盘恢复在信任不足时必须降级为模拟，而非真放实盘。"""
    store = StrategyStore(tmp_path / "k.db")
    ctl = StrategyControlService(store, idempotency_seconds=0, cooldown_seconds=0)

    draft_id = _seed_strategy(store, status="draft")
    with pytest.raises(StrategyControlError) as exc:
        ctl.control(draft_id, ControlCommand(action="stop", idempotency_key="kg-1"),
                    owner_scope="GUEST", owner_id="")
    assert exc.value.code == "STRATEGY_STATE_INVALID"

    live_id = _seed_strategy(store, status="live")
    ctl.control(live_id, ControlCommand(action="stop", idempotency_key="kg-2"),
                owner_scope="GUEST", owner_id="")
    resumed = ctl.control(
        live_id, ControlCommand(action="start", idempotency_key="kg-3"),
        owner_scope="GUEST", owner_id="", trust_level="L1", risk_blocked=False)
    assert resumed["to"] == "simulating" and resumed["degraded"] is True
    assert resumed["reason"] == "TRUST_BELOW_LIVE"


# --- 不变量 2：fail-closed 下单闸门 --------------------------------------
from quant_desk.local.order_gate import CODE_ADVICE_REQUIRED, check_order_source


@pytest.mark.kernel_guard
def test_invariant_2_fail_closed_order_gate():
    """直连下单不带 advice_id 一律拒绝，且审计动作标记为拦截。"""
    decision = check_order_source(
        advice_id=None, side="buy", stock_no="600000", advice=None)
    assert decision.ok is False
    assert decision.code == CODE_ADVICE_REQUIRED
    assert "blocked" in decision.audit_action


# --- 不变量 3：回环白名单 + 零出网 ---------------------------------------
from quant_desk.config import Settings
from quant_desk.llm_config import LlmConfig


@pytest.mark.kernel_guard
def test_invariant_3_loopback_and_no_egress():
    """本机网关默认全在回环地址；AI 默认关闭，未配 Key 不算可用。"""
    s = Settings()
    for name in ("fqgate", "kkdate", "kktrade", "api", "market"):
        cfg = getattr(s, name, None)
        if cfg is None or not hasattr(cfg, "base_url"):
            continue
        assert "127.0.0.1" in cfg.base_url or "localhost" in cfg.base_url, name
    llm = LlmConfig()
    assert llm.enabled is False and not llm.api_key


# --- 不变量 4：转实盘双门槛 ----------------------------------------------
from quant_desk.paper_trading import PaperTradingAccount


@pytest.mark.kernel_guard
def test_invariant_4_live_gate_dual_threshold(tmp_path):
    """没有卖出记录时模拟胜率判不了，双门槛不放行，且 paper_win_rate 为 None。"""
    acct = PaperTradingAccount(storage_path=tmp_path / "p.json")
    verdict = acct.can_go_live(min_days=20, backtest_win_rate=0.6)
    assert verdict["can_go_live"] is False
    assert verdict["paper_win_rate"] is None
    assert any("判不了" in reason for reason in verdict["blockers"])


# --- 不变量 5：回测撮合 + T+5 台账 ---------------------------------------
@pytest.mark.kernel_guard
def test_invariant_5_backtest_fills_and_settle_pending(tmp_path):
    """逐笔成交带佣金被记录；结算缺结果时 get_outcome 返回 None（前端据此显示待结算，而非 0）。"""
    pytest.importorskip("backtrader")
    from quant_desk.advice import AdviceStore
    from quant_desk.advice.review import _pnl
    from quant_desk.backtest.engine import run_backtest
    from quant_desk.backtest.offline_sample import sample_klines

    result = run_backtest(sample_klines("USHA", "600000", 120), strategy="sma_cross")
    assert result["fills"], "逐笔成交不应为空"
    assert "commission" in result["fills"][0]

    # 没有结算结果时，复盘与台账判不了：_pnl(None) 必须是 None，不拿 0 顶替
    assert _pnl(None) is None
    store = AdviceStore(tmp_path / "advice.db")
    assert store.get_outcome("no-such-advice") is None
