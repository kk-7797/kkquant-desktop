"""relay 的 WebSocket 端点：``/api/trader-tunnel``。

guling-trader 的 ``config.ws_endpoint`` 填 ``127.0.0.1:18788`` 即可连入
（其 ``_normalize_endpoint`` 会把 IP 补全成 ``ws://127.0.0.1:18788/api/trader-tunnel``）。
"""
from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .hub import TraderHub, TraderSession

logger = logging.getLogger(__name__)

router = APIRouter()


def _hub(ws: WebSocket) -> TraderHub:
    return ws.app.state.hub


async def _send(ws: WebSocket, frame: dict[str, Any]) -> None:
    await ws.send_text(json.dumps(frame, ensure_ascii=False))


@router.websocket("/api/trader-tunnel")
async def trader_tunnel(ws: WebSocket) -> None:
    """受控端长连接：握手 → 收发 RPC → 上报事件。"""
    await ws.accept()
    hub = _hub(ws)
    session: TraderSession | None = None
    try:
        while True:
            raw = await ws.receive_text()
            try:
                frame = json.loads(raw)
            except json.JSONDecodeError:
                logger.warning("收到非 JSON 帧，已忽略：%s", raw[:200])
                continue
            if not isinstance(frame, dict):
                continue

            ftype = frame.get("type")

            if ftype == "hello":
                device_id = str(frame.get("device_id") or "").strip()
                if not device_id:
                    await _send(ws, {"type": "reject", "reason": "missing_device_id"})
                    break
                session = TraderSession(device_id=device_id, ws=ws)
                resp = await hub.on_hello(session, frame)
                await _send(ws, resp)

                if resp.get("type") == "pair_pending":
                    if hub.auto_pair:
                        # 本机授信：免人工输入配对码，直接签发长期 token
                        bind = hub.bind_ok_frame(session)
                        await _send(ws, bind)
                        session.account_name = bind.get("account_name")
                        hub.attach(session)
                        logger.info("受控端已自动配对并上线 device=%s", device_id)
                    else:
                        logger.info("等待人工确认配对码 device=%s", device_id)
                elif resp.get("type") == "welcome":
                    hub.attach(session)
                    logger.info("受控端已恢复会话并上线 device=%s", device_id)
                else:
                    logger.warning("握手被拒 device=%s reason=%s",
                                   device_id, resp.get("reason"))
                    break

            elif ftype == "reply":
                if not hub.resolve_reply(frame):
                    logger.warning("收到无主 reply 帧 id=%s（可能已超时作废）",
                                   frame.get("id"))

            else:
                # 受控端主动事件（order_watch / watchlist_watch 等），留痕给前端审计
                event = {"ts": frame.get("ts"), "type": ftype,
                         "device_id": (session.device_id if session else None)}
                if isinstance(frame.get("payload"), dict):
                    event.update(frame["payload"])
                else:
                    event["payload"] = frame.get("payload")
                hub._push_event(event)

    except WebSocketDisconnect:
        logger.info("受控端断开 device=%s",
                    session.device_id if session else "(握手前)")
    except Exception as exc:  # 任何异常都不能让 relay 进程挂掉
        logger.exception("受控端连接异常：%s", exc)
    finally:
        if session is not None:
            hub.detach(session.device_id)
