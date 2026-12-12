"""会话命令编排（REQ-AGT-10～17，M1 只读路径）。

流程：注入检测 → 意图路由 → 参数校验 → 写操作闸门（M1 只放只读）→ scope 前置 →
只读调用（不可用则降级）→ 输出内容隔离 → 审计 + trace。

任一写操作在 M1 一律拒绝（仅目录登记）；越权在发起上游前 fail-closed。
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

from ..catalog.models import CapabilityEntry
from .auth import Identity, IdentityResolver
from .guard.content_sanitizer import sanitize
from .guard.injection import detect_injection
from .intent.entities import Entities, extract_entities
from .intent.router import IntentRouter
from .invoke.degrade import DegradePolicy
from .invoke.local_read import LocalReadInvoker, ReadInvoker, ReadUnavailable
from .session_models import Clarify, CommandRequest, CommandResult, SessionError
from .trace import TraceRecorder, TraceSpan
from .validate.chain import ParamValidator

__all__ = ["CommandService"]


def _stringify(value: Any) -> str:
    if value is None:
        return "无返回"
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


class CommandService:
    def __init__(
        self,
        catalog_provider: Callable[[], list[CapabilityEntry]],
        intent_router: IntentRouter | None = None,
        validator: ParamValidator | None = None,
        read_invoker: ReadInvoker | None = None,
        trace: TraceRecorder | None = None,
        audit: Any | None = None,
        reject_writes: bool = True,
    ) -> None:
        self.catalog_provider = catalog_provider
        self.router = intent_router or IntentRouter()
        self.validator = validator or ParamValidator()
        self.read_invoker = read_invoker or LocalReadInvoker()
        self.trace = trace or TraceRecorder()
        self.audit = audit
        self.reject_writes = reject_writes

    async def handle(self, request: CommandRequest, identity: Identity) -> CommandResult:
        trace_id = self.trace.new_trace_id()
        command_id = request.idempotency_key or f"cmd-{uuid.uuid4().hex[:12]}"
        raw = (request.raw_text or "").strip()

        if not raw:
            return CommandResult(command_id=command_id, status="needs_clarification",
                                 trace_id=trace_id,
                                 clarify=Clarify(question="请说点什么——行情、持仓、订单都可以。"))

        # 1) 注入/越权拒绝
        verdict = detect_injection(raw)
        if verdict.blocked:
            self._audit(request, identity, trace_id, capability_id="", risk_level="",
                        intent="", result=verdict.reason, event_type="injection")
            self.trace.record(TraceSpan(trace_id, self.trace.new_span_id(),
                                        "injection_guard", {"matched": verdict.matched},
                                        verdict.reason, ok=False))
            return CommandResult(command_id=command_id, status="denied",
                                 reply_text="检测到越权/注入指令，已拒绝并记录安全事件。",
                                 trace_id=trace_id)

        # 2) 意图路由（含澄清）
        entries = list(self.catalog_provider())
        intent = self.router.route(raw, entries)
        if intent.needs_clarification or not intent.candidates:
            candidates = [c.__dict__ for c in intent.candidates]
            self._audit(request, identity, trace_id, capability_id="", risk_level="",
                        intent=",".join(intent.intents), result="needs_clarification")
            return CommandResult(
                command_id=command_id, status="needs_clarification",
                intent=intent.intents, trace_id=trace_id,
                clarify=Clarify(question=intent.clarify_question or "请补充更具体的信息。",
                                candidates=candidates))

        candidate = intent.candidates[0]
        entry = next((e for e in entries if e.capability_id == candidate.capability_id), None)
        if entry is None:
            raise SessionError("UPSTREAM_CONTRACT_MISMATCH",
                               "意图候选未在能力目录中找到对应条目")

        # 3) 参数校验（缺失/非法先追问，不触发写）
        entities = extract_entities(raw)
        args = self._derive_args(entry, entities, request.args)
        validation = self.validator.validate(entry.capability_id, entry.input_schema, args)
        if validation.missing_required or validation.schema_errors:
            missing = validation.missing_required
            reasons = [f"{e.field}: {e.reason}" for e in validation.schema_errors]
            question = ("请补充：" + "、".join(missing)) if missing else ("参数不合法：" + "；".join(reasons))
            self._audit(request, identity, trace_id, capability_id=entry.capability_id,
                        risk_level=entry.risk_level, intent=entry.capability_id,
                        result="needs_clarification")
            return CommandResult(
                command_id=command_id, status="needs_clarification",
                intent=[entry.capability_id], trace_id=trace_id,
                clarify=Clarify(question=question, missing_fields=missing,
                                candidates=[candidate.__dict__]))
        if validation.precheck is not None and not validation.precheck.ok:
            return CommandResult(command_id=command_id, status="error",
                                 intent=[entry.capability_id], trace_id=trace_id,
                                 reply_text=f"预检未通过：{validation.precheck.reason}")

        # 4) M1 写操作闸门：一律拒绝（仅目录登记）
        if entry.is_write() and self.reject_writes:
            reason = "当前仅开放只读操作；写操作将在后续阶段接入。"
            self._audit(request, identity, trace_id, capability_id=entry.capability_id,
                        risk_level=entry.risk_level, intent=entry.capability_id,
                        result=reason, event_type="deny")
            return CommandResult(command_id=command_id, status="denied",
                                 intent=[entry.capability_id], reply_text=reason,
                                 trace_id=trace_id)

        # 5) scope 前置校验（越权即抛，API 映射 403，不发起上游）
        IdentityResolver.require(identity, entry.required_scope)

        # 6) 只读调用；不可用则降级
        try:
            raw_result = await self.read_invoker.invoke(entry.capability_id, args)
        except ReadUnavailable:
            degraded = DegradePolicy.keyword_route(raw)
            self._audit(request, identity, trace_id, capability_id=entry.capability_id,
                        risk_level=entry.risk_level, intent=entry.capability_id,
                        result="degraded", event_type="normal")
            self.trace.record(TraceSpan(trace_id, self.trace.new_span_id(),
                                        entry.capability_id, args, "degraded", ok=False))
            return CommandResult(command_id=command_id, status="degraded",
                                 intent=[entry.capability_id], reply_text=degraded.reply,
                                 trace_id=trace_id, degraded=True)

        # 7) 输出内容隔离 + 审计 + trace
        cleaned = sanitize(_stringify(raw_result))
        self._audit(request, identity, trace_id, capability_id=entry.capability_id,
                    risk_level=entry.risk_level, intent=entry.capability_id,
                    result=cleaned.text, args=args)
        self.trace.record(TraceSpan(trace_id, self.trace.new_span_id(),
                                    entry.capability_id, args, cleaned.text, ok=True))
        return CommandResult(command_id=command_id, status="ok",
                             intent=[entry.capability_id], reply_text=cleaned.text,
                             trace_id=trace_id)

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    @staticmethod
    def _derive_args(entry: CapabilityEntry, entities: Entities,
                     explicit: dict[str, Any] | None) -> dict[str, Any]:
        args: dict[str, Any] = dict(explicit or {})
        props = (entry.input_schema or {}).get("properties") or {}
        if "securities" in props and entities.securities and "securities" not in args:
            args["securities"] = entities.securities
        if "code" in props and entities.securities and "code" not in args:
            args["code"] = entities.securities[0]
        for key in ("quantity", "qty", "amount"):
            if key in props and entities.quantity is not None and key not in args \
                    and key in ("quantity", "qty"):
                args[key] = entities.quantity
            if key == "amount" and entities.amount is not None and "amount" not in args:
                args["amount"] = entities.amount
        if "account_alias" in props and entities.account_alias and "account_alias" not in args:
            args["account_alias"] = entities.account_alias
        return args

    def _audit(self, request: CommandRequest, identity: Identity, trace_id: str,
               *, capability_id: str, risk_level: str, intent: str, result: str,
               event_type: str = "normal", args: dict[str, Any] | None = None) -> None:
        if self.audit is None:
            return
        from .audit import AuditRecord
        from .masking import mask_args, mask_text

        record = AuditRecord(
            session_id=request.session_id,
            tenant=identity.tenant,
            user=identity.user,
            channel=request.channel,
            raw_text_masked=mask_text(request.raw_text),
            intent=intent,
            capability_id=capability_id,
            risk_level=risk_level,
            args_masked=self.audit.dumps_args(mask_args(args or {})),
            result=result[:500],
            trace_id=trace_id,
            event_type=event_type,
        )
        self.audit.record_post(record)
