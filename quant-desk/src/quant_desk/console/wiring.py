"""控制面装配工厂（联调入口）。

把能力目录、审计、只读/写调用、确认单、回滚与会话接口串成一个可运行栈；
真实联调时只需把 ``read_invoker`` / ``write_invoker`` 换成 integrations 中的
真实适配器（``AgentChatReadInvoker`` / ``AgentToolExecutorAdapter``），无需改本文件。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..catalog.store import CatalogStore
from .audit import AuditRecorder
from .auth import IdentityResolver
from .config import ConsoleConfig
from .confirmation.service import ConfirmationService
from .idempotency.manager import IdempotencyManager
from .invoke.local_read import LocalReadInvoker
from .rollback.executor import RollbackExecutor
from .session_service import CommandService
from .settings import ConsoleSettings
from .trace import TraceRecorder
from .write_flow import WriteFlow

__all__ = ["ConsoleStack", "build_console_stack", "install_console_stack"]


@dataclass
class ConsoleStack:
    config: ConsoleConfig
    settings: ConsoleSettings
    store: CatalogStore
    audit: AuditRecorder
    trace: TraceRecorder
    identity_resolver: IdentityResolver
    command_service: CommandService
    confirmations: ConfirmationService
    write_flow: WriteFlow
    rollback_executor: RollbackExecutor


def build_console_stack(config: ConsoleConfig, *, read_invoker: Any | None = None,
                        write_invoker: Any | None = None,
                        confirmations: ConfirmationService | None = None,
                        idempotency: IdempotencyManager | None = None,
                        settings: ConsoleSettings | None = None) -> ConsoleStack:
    config.validate()
    resolved_settings = settings or ConsoleSettings.from_env()
    resolved_settings.validate()
    store = CatalogStore(config.catalog_path)
    audit = AuditRecorder(config.audit_db_path)
    trace = TraceRecorder()

    def _provider() -> list[Any]:
        current = store.current()
        return current.capability_entries() if current else []

    read = read_invoker or LocalReadInvoker()
    confirm = confirmations or ConfirmationService()
    write = write_invoker or read

    command_service = CommandService(
        catalog_provider=_provider,
        read_invoker=read,
        trace=trace,
        audit=audit,
    )
    write_flow = WriteFlow(
        write,
        confirmations=confirm,
        idempotency=idempotency or IdempotencyManager(),
    )
    rollback_executor = RollbackExecutor(write.invoke)

    return ConsoleStack(
        config=config,
        settings=resolved_settings,
        store=store,
        audit=audit,
        trace=trace,
        identity_resolver=IdentityResolver(token=config.token),
        command_service=command_service,
        confirmations=confirm,
        write_flow=write_flow,
        rollback_executor=rollback_executor,
    )


def install_console_stack(app: Any, stack: ConsoleStack,
                          *, enable_session: bool = True) -> None:
    from .app import install_console
    from .session_api import build_session_router

    install_console(app, stack.config)
    if enable_session:
        app.include_router(build_session_router(
            stack.command_service,
            stack.config,
            confirmations=stack.confirmations,
            rollback_executor=stack.rollback_executor,
        ))
