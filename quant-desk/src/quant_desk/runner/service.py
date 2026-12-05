"""运行引擎面（S3 / B4）：运行台账、tick 编排与执行决策归内核。

``RunManager`` 不是叶子服务——它的入参是行情、通道回报与模拟盘账本，出参是推给
前端的运行事件。按 ``monitor`` 的同一打法切：

- **状态与决策**（运行实例台账、tick 编排、策略实例、风控闸门、信号去重、
  委托对账判定）跟着库走，由持有库的一侧（http 模式即 kkcore）负责；- **I/O**（行情取数、通道探测/下单/委托回报、模拟盘账本、交易规则、风控规则）
  留在客户端。内核把要做的动作挂到「作业」上，客户端 ``pump`` 取走、执行完
  ``resume`` 回填，内核不反连 api。

inproc 模式不建作业：``RunManager`` 直接调本进程 I/O，行为与拆分前一致。
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from contextvars import ContextVar
from typing import Any

from .manager import RunManager
from .store import RunInstance, RunStore

__all__ = ["RunBridge", "RunService"]

logger = logging.getLogger(__name__)

# 当前作业：每个运行实例的 tick 循环（或一次手动 tick）是一个作业，
# 它产生的 I/O 请求通过 ContextVar 挂回自己，互不串线。
_CURRENT: ContextVar[_Job | None] = ContextVar("qd_run_job", default=None)


class _Job:
    """一个可被客户端驱动的引擎作业（tick 循环 / 手动 tick / 对账 / 强平）。"""

    def __init__(self, job_id: str) -> None:
        self.id = job_id
        self.task: asyncio.Task | None = None
        self.pending: tuple[str, dict[str, Any]] | None = None
        self.reply: asyncio.Future | None = None
        # 状态变化时唤醒等待中的 pump；每次通知换一个新 Event
        self.changed = asyncio.Event()
        self.result: Any = None

    def notify(self) -> None:
        event, self.changed = self.changed, asyncio.Event()
        event.set()


class RunBridge:
    """内核 → 客户端的 I/O 桥：请求挂起、由客户端取走并回填。"""

    def __init__(self) -> None:
        self._jobs: dict[str, _Job] = {}
        self._seq = 0

    def spawn(self, job_id: str, coro: Coroutine[Any, Any, Any]) -> asyncio.Task:
        job = _Job(job_id)
        self._jobs[job_id] = job

        async def _runner() -> Any:
            _CURRENT.set(job)
            return await coro

        job.task = asyncio.create_task(_runner())
        return job.task

    def spawn_once(self, prefix: str, coro: Coroutine[Any, Any, Any]) -> str:
        """一次性作业（手动 tick / 对账 / 强平）：同实例可并发，编号区分。"""
        self._seq += 1
        job_id = f"{prefix}#{self._seq}"
        self.spawn(job_id, coro)
        return job_id

    async def request(self, op: str, payload: dict[str, Any]) -> Any:
        job = _CURRENT.get()
        if job is None:
            raise RuntimeError("运行引擎 I/O 请求不在驱动作业内")
        job.pending = (op, dict(payload or {}))
        job.reply = asyncio.get_running_loop().create_future()
        job.notify()
        try:
            return await job.reply
        finally:
            job.pending = None
            job.reply = None

    async def pump(self, job_id: str, *, wait: float = 1.5) -> dict[str, Any]:
        """取下一步：``op``（要客户端执行的 I/O）、``busy``（还在算）、``done``。"""
        job = self._jobs.get(job_id)
        if job is None:
            return {"kind": "done"}
        while True:
            if job.pending is not None:
                op, payload = job.pending
                return {"kind": "op", "op": op, "payload": payload}
            task = job.task
            if task is not None and task.done():
                return self._finish(job_id, job)
            event = job.changed
            if job.pending is not None or (task is not None and task.done()):
                continue
            try:
                await asyncio.wait_for(event.wait(), wait)
            except TimeoutError:
                # 引擎在研究策略 / 算信号，客户端稍后再问
                return {"kind": "busy", "retry": 0.2}

    def resume(self, job_id: str, reply: Any) -> bool:
        job = self._jobs.get(job_id)
        if job is None or job.reply is None or job.reply.done():
            return False
        job.reply.set_result(reply)
        return True

    def drop(self, job_id: str) -> None:
        job = self._jobs.pop(job_id, None)
        if job is not None and job.task is not None and not job.task.done():
            job.task.cancel()

    def shutdown(self) -> None:
        for job_id in list(self._jobs):
            self.drop(job_id)

    def _finish(self, job_id: str, job: _Job) -> dict[str, Any]:
        self._jobs.pop(job_id, None)
        if job.task is None or job.task.cancelled():
            return {"kind": "done"}
        exc = job.task.exception()
        if exc is not None:
            logger.warning("运行作业 %s 异常结束：%s", job_id, exc)
            return {"kind": "done"}
        return {"kind": "done", "result": job.task.result()}


class RunService:
    """句柄 ``run``：运行实例台账 + tick 引擎（I/O 交给客户端执行）。"""

    def __init__(self, kernel: Any) -> None:
        self._bridge = RunBridge()
        self._mgr = RunManager(
            store=RunStore(kernel.db_path),
            strategy_service=kernel.strategy(),
            market=None, paper_account=None, fqgate_trade=None, trader=None,
            registry=None, advice=kernel.advice(),
            data_store=kernel.data_store(), bridge=self._bridge)

    # --- 台账（纯读）--------------------------------------------------------

    def list(self, *, status: str = "", owner_scope: str = "",
             owner_id: str = "") -> list[RunInstance]:
        return self._mgr.store.list(
            status=status, owner_scope=owner_scope, owner_id=owner_id)

    def get(self, run_id: str) -> RunInstance | None:
        return self._mgr.store.get(run_id)

    def list_events(self, run_id: str, limit: int = 50,
                    kind: str = "") -> list[dict[str, Any]]:
        return self._mgr.store.list_events(run_id, limit=limit, kind=kind)

    def list_orders(self, run_ids: list[str], *, since: str = "") -> list[dict[str, Any]]:
        return self._mgr.store.list_orders(list(run_ids), since=since)

    def list_open_orders(self, run_id: str) -> list[dict[str, Any]]:
        return self._mgr.store.list_open_orders(run_id)

    # --- 生命周期 -----------------------------------------------------------

    async def start_run(self, *, strategy_id: str, mode: str,
                        channel: str = "", symbols: list[str],
                        capital: float = 100_000.0,
                        tick_interval: int = 60,
                        owner_scope: str = "GUEST",
                        owner_id: str = "",
                        account_slot: int = 0) -> RunInstance:
        return await self._mgr.start_run(
            strategy_id=strategy_id, mode=mode, channel=channel,
            symbols=symbols, capital=capital, tick_interval=tick_interval,
            owner_scope=owner_scope, owner_id=owner_id,
            account_slot=account_slot)

    async def stop_run(self, run_id: str) -> RunInstance:
        run = await self._mgr.stop_run(run_id)
        self._bridge.drop(run_id)
        return run

    async def delete_run(self, run_id: str) -> None:
        await self._mgr.delete_run(run_id)
        self._bridge.drop(run_id)

    async def recover(self) -> int:
        return await self._mgr.recover()

    async def channel_readiness(self, channel: str) -> dict[str, Any]:
        """通道探测要客户端执行，因此也走一次性作业。"""
        return {"job": self._bridge.spawn_once(
            channel, self._mgr.channel_readiness(channel))}

    # --- 作业（客户端 pump / resume 驱动）-----------------------------------

    async def manual_tick(self, run_id: str) -> dict[str, Any]:
        run = self._mgr.store.get(run_id)
        if run is None:
            raise ValueError(f"运行实例 {run_id} 不存在")
        if run.status != "running":
            raise ValueError("实例已停止，无法执行 tick")
        return {"job": self._bridge.spawn_once(
            run_id, self._mgr._tick(run, manual=True))}

    async def reconcile_live(self, run_id: str) -> dict[str, Any]:
        run = self._mgr.store.get(run_id)
        if run is None or run.mode != "live":
            # 非实盘实例无需对账：直接把当前状态回给客户端，不建作业
            return {"job": "", "result": run}
        return {"job": self._bridge.spawn_once(
            run_id, self._mgr.reconcile_live(run_id))}

    async def live_force_exit(self, run_id: str, symbol: str, qty: int,
                              price: float, *, reason: str) -> dict[str, Any]:
        return {"job": self._bridge.spawn_once(run_id, self._mgr.live_force_exit(
            run_id, symbol, qty, price, reason=reason))}

    async def pump(self, job_id: str) -> dict[str, Any]:
        return await self._bridge.pump(job_id)

    def resume(self, job_id: str, reply: Any) -> bool:
        return self._bridge.resume(job_id, reply)

    # --- 收尾 ---------------------------------------------------------------

    def shutdown(self) -> None:
        self._mgr.shutdown()
        self._bridge.shutdown()

    def close(self) -> None:
        self.shutdown()
