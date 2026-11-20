"""TraderHub：内嵌 mini-relay 的核心（连接注册 + RPC 编排 + 配对）。

为什么需要它
------------
guling-trader 是**出向 WS 客户端**（连云端 relay 被云端调用），本机没有入向接口，
所以 Octop / Web 工作台都调不动它。本模块在本机起一个极简 relay，让 guling-trader
连上来，本工程再反向对它发 RPC——**零改动 guling-trader 源码**，只需在它的
``config.json`` 里把 ``ws_endpoint`` 填成 ``127.0.0.1:18788``。

协议（与 guling-trader 源码逐条对齐）
------------------------------------
握手（trader → relay）::

    {"type":"hello","mode":"pair_init"|"resume","device_id","user_id","tenant_id",
     "client_ver","agent_token"}

relay → trader::

    pair_init → {"type":"pair_pending","code","expires_at"}
                随后 {"type":"bind_ok","account_name","agent_token","session_id"}
    resume    → {"type":"welcome"} | {"type":"reject","reason"}

RPC（relay → trader）::

    {"type":"call","id","method","params"}
    ← {"type":"reply","id","ok","result":<contract v2 信封>,"error"}
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# guling-trader dispatcher_constants.METHOD_WHITELIST —— 本工程不得越权调用
METHOD_WHITELIST = frozenset({
    "tools/list", "balance", "position", "orders_active", "orders_filled",
    "settlement", "watchlist", "list_accounts", "buy", "sell", "cancel",
    "confirm_external_cancel", "switch_account", "query_order",
    "market.health", "market.quote", "market.klines",
})

# 非交易类：不进幂等台账、不需要 client_order_id
READONLY_METHODS = frozenset({
    "tools/list", "balance", "position", "orders_active", "orders_filled",
    "settlement", "watchlist", "list_accounts", "query_order",
    "market.health", "market.quote", "market.klines",
})


class TraderOffline(RuntimeError):
    """没有任何 guling-trader 受控端在线。"""


class TraderTimeout(RuntimeError):
    """RPC 在预算内未回执。真相不可知（可能已提交），绝不可据此重试下单。"""


@dataclass
class TraderSession:
    """一个在线的 guling-trader 受控端。"""

    device_id: str
    ws: Any                      # fastapi.WebSocket（避免强类型依赖，便于单测）
    user_id: str = ""
    tenant_id: str = "default"
    client_ver: str = ""
    account_name: str | None = None
    broker: str | None = None
    connected_at: float = field(default_factory=time.time)

    @property
    def label(self) -> str:
        return self.account_name or self.device_id


class TraderHub:
    """受控端连接注册表 + RPC 编排器。"""

    def __init__(self, call_timeout_secs: float = 30.0,
                 pair_code_ttl_secs: int = 300,
                 auto_pair: bool = True,
                 event_buffer: int = 200) -> None:
        self.call_timeout_secs = call_timeout_secs
        self.pair_code_ttl_secs = pair_code_ttl_secs
        self.auto_pair = auto_pair
        # device_id → session（同一 device 重连会覆盖，旧连接由 ws 层负责 detach）
        self.sessions: dict[str, TraderSession] = {}
        self._pending: dict[str, asyncio.Future] = {}
        self._pending_owner: dict[str, str] = {}   # rpc_id → device_id
        self._events: deque[dict[str, Any]] = deque(maxlen=event_buffer)
        self._pair_codes: dict[str, tuple[str, float]] = {}  # device_id → (code, expires)
        # 事件订阅者（Web 工作台的实时审计流）；回调抛异常不得影响 RPC 主链路
        self._subscribers: list[Callable[[dict[str, Any]], Any]] = []

    def subscribe(self, callback: Callable[[dict[str, Any]], Any]) -> Callable[[], None]:
        """注册事件回调，返回取消订阅函数。"""
        self._subscribers.append(callback)
        return lambda: self._subscribers.remove(callback) \
            if callback in self._subscribers else None

    # --- 连接生命周期 -----------------------------------------------------

    def attach(self, session: TraderSession) -> None:
        old = self.sessions.get(session.device_id)
        if old is not None and old is not session:
            logger.info("受控端重连，替换旧会话 device=%s", session.device_id)
            self._fail_pending(old.device_id, "受控端重连，本笔结果不可知")
        self.sessions[session.device_id] = session
        self._push_event({"type": "session_online", "device_id": session.device_id,
                          "label": session.label, "ts": session.connected_at})

    def detach(self, device_id: str) -> None:
        self.sessions.pop(device_id, None)
        self._pair_codes.pop(device_id, None)
        self._fail_pending(device_id, "受控端断开，本笔结果不可知")
        self._push_event({"type": "session_offline", "device_id": device_id,
                          "ts": time.time()})

    @property
    def online(self) -> bool:
        return bool(self.sessions)

    def session(self, device_id: str | None = None) -> TraderSession | None:
        """取一个在线受控端；未指定时取最近连接的那个。"""
        if not self.sessions:
            return None
        if device_id:
            return self.sessions.get(device_id)
        return max(self.sessions.values(), key=lambda s: s.connected_at)

    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {"device_id": s.device_id, "label": s.label, "user_id": s.user_id,
             "tenant_id": s.tenant_id, "client_ver": s.client_ver, "broker": s.broker,
             "account_name": s.account_name,
             "connected_secs": round(time.time() - s.connected_at, 1)}
            for s in self.sessions.values()
        ]

    def events(self) -> list[dict[str, Any]]:
        return list(self._events)

    def publish(self, event: dict[str, Any]) -> None:
        """对外发布业务事件（策略信号/状态变更/紧急处置等）。

        事件会进入环形缓冲区并推送给所有 WebSocket 订阅者。
        订阅者抛异常不影响主链路。
        """
        self._push_event(event)

    def _push_event(self, event: dict[str, Any]) -> None:
        self._events.append(event)
        event.setdefault("ts", time.time())
        for cb in list(self._subscribers):
            try:
                cb(event)
            except Exception:  # 订阅者故障绝不能拖垮 RPC
                logger.debug("事件订阅回调失败：%s", event.get("type"))

    # --- RPC ---------------------------------------------------------------

    async def call(self, method: str, params: dict[str, Any] | None = None,
                   device_id: str | None = None,
                   timeout: float | None = None) -> dict[str, Any]:
        """发一个 call 帧并等待 reply 帧，返回**完整的 reply 帧**。

        调用方应自行检查 ``ok`` 与 ``result``（contract v2 信封）。注意
        ``ok=False`` **不等于未提交**——超时/未知结果时 envelope 会是
        ``submitted_unconfirmed``，此时唯一安全动作是用同一 client_order_id 原样重发。
        """
        if method not in METHOD_WHITELIST:
            raise ValueError(f"方法 '{method}' 不在 guling-trader 白名单内")
        session = self.session(device_id)
        if session is None:
            raise TraderOffline(
                "没有在线的 guling-trader 受控端。请启动 guling-trader 并把配置里的 "
                "ws_endpoint 设为 127.0.0.1:18788")

        rpc_id = uuid.uuid4().hex[:16]
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[rpc_id] = fut
        self._pending_owner[rpc_id] = session.device_id

        frame = {"type": "call", "id": rpc_id, "method": method,
                 "params": params or {}}
        try:
            await session.ws.send_text(json.dumps(frame, ensure_ascii=False))
        except Exception as exc:
            self._pending.pop(rpc_id, None)
            self._pending_owner.pop(rpc_id, None)
            self.detach(session.device_id)
            raise TraderOffline(f"向受控端发送指令失败（连接已断）：{exc}") from exc

        budget = timeout if timeout is not None else self.call_timeout_secs
        try:
            return await asyncio.wait_for(fut, budget)
        except TimeoutError as exc:
            self._pending.pop(rpc_id, None)
            self._pending_owner.pop(rpc_id, None)
            raise TraderTimeout(
                f"'{method}' 超过 {budget}s 未回执：结果不可知，请勿换新 id 重发"
            ) from exc

    def resolve_reply(self, frame: dict[str, Any]) -> bool:
        """收到 reply 帧时结算挂起的 RPC。返回是否匹配到了挂起请求。"""
        rpc_id = frame.get("id")
        fut = self._pending.pop(rpc_id, None)
        self._pending_owner.pop(rpc_id, None)
        if fut is None or fut.done():
            return False
        fut.set_result(frame)
        return True

    def _fail_pending(self, device_id: str, reason: str) -> None:
        for rpc_id, owner in list(self._pending_owner.items()):
            if owner != device_id:
                continue
            fut = self._pending.pop(rpc_id, None)
            self._pending_owner.pop(rpc_id, None)
            if fut is not None and not fut.done():
                fut.set_exception(TraderTimeout(reason))

    # --- 握手 ---------------------------------------------------------------

    def _new_pair_code(self) -> str:
        return f"{secrets.randbelow(1_000_000):06d}"

    async def on_hello(self, session: TraderSession, frame: dict[str, Any]) -> dict[str, Any]:
        """处理 hello 帧，返回要回给受控端的应答（可能不止一帧，见 auto_pair）。"""
        mode = frame.get("mode")
        session.user_id = str(frame.get("user_id") or "")
        session.tenant_id = str(frame.get("tenant_id") or "default")
        session.client_ver = str(frame.get("client_ver") or "")

        if mode == "pair_init":
            code = self._new_pair_code()
            self._pair_codes[session.device_id] = (
                code, time.time() + self.pair_code_ttl_secs)
            logger.info("配对请求 device=%s code=%s（本机自动配对=%s）",
                        session.device_id, code, self.auto_pair)
            return {"type": "pair_pending", "code": code,
                    "expires_at": time.time() + self.pair_code_ttl_secs}

        if mode == "resume":
            token = frame.get("agent_token")
            if not token:
                return {"type": "reject", "reason": "token_invalid"}
            return {"type": "welcome"}

        return {"type": "reject", "reason": f"unsupported_mode:{mode}"}

    def bind_ok_frame(self, session: TraderSession,
                      account_name: str = "本机受控端") -> dict[str, Any]:
        """本机组网授信：直接签发长期 token 完成绑定（免人工输入配对码）。"""
        token = secrets.token_urlsafe(32)
        self._pair_codes.pop(session.device_id, None)
        return {
            "type": "bind_ok",
            "account_name": account_name,
            "agent_token": token,
            "session_id": uuid.uuid4().hex,
        }

    def pending_pair_code(self, device_id: str) -> str | None:
        entry = self._pair_codes.get(device_id)
        if entry is None:
            return None
        code, expires = entry
        if expires < time.time():
            self._pair_codes.pop(device_id, None)
            return None
        return code
