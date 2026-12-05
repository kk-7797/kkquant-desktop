"""内核作业桥（S3 / B4）：把内核里的 I/O 请求挂起，交给客户端执行并回填。

引擎面服务（运行引擎、Agent）的**状态与决策**在内核，**I/O** 在客户端。
内核不能反连 api，因此采用拉取式驱动：客户端 ``pump`` 取走待办动作、本地执行完
``resume`` 回填；内核侧只负责把一个作业的请求挂起、等结果。

一个作业（job）= 一段由客户端逐步驱动的协程（tick 循环、一次对话…）。作业内部
通过 ContextVar 认领自己，因此同一服务里的并发作业不会串线。
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from contextvars import ContextVar
from typing import Any

__all__ = ["JobBridge"]

logger = logging.getLogger(__name__)

_CURRENT: ContextVar[_Job | None] = ContextVar("qd_core_job", default=None)


class _Job:
    """一个可被客户端驱动的引擎作业。"""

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


class JobBridge:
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
        """一次性作业（对话 / 手动 tick / 对账 / 强平）：同前缀可并发，编号区分。"""
        self._seq += 1
        job_id = f"{prefix}#{self._seq}"
        self.spawn(job_id, coro)
        return job_id

    async def request(self, op: str, payload: dict[str, Any]) -> Any:
        job = _CURRENT.get()
        if job is None:
            raise RuntimeError("内核 I/O 请求不在驱动作业内")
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
                # 内核在研究策略 / 算信号，客户端稍后再问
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
            logger.warning("内核作业 %s 异常结束：%s", job_id, exc)
            return {"kind": "done"}
        return {"kind": "done", "result": job.task.result()}
