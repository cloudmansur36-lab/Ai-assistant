"""Live call WebSocket.

Used by the Android app's Live AI Call screen: streams transcript segments and
call state, and accepts take-over / end commands. Each message opens its own DB
session so a long-lived socket never holds a transaction open.

Scaling note: this hub is per-instance. With more than one Cloud Run instance
the fan-out must move to Redis Pub/Sub (see docs/ARCHITECTURE.md); the single
voice-gateway instance is the writer of record either way.
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.db import SessionLocal
from app.core.security import TokenError, decode_access_token
from app.models.calls import Call
from app.models.identity import User
from app.services import calls as calls_service

router = APIRouter()
logger = logging.getLogger(__name__)


class CallHub:
    def __init__(self) -> None:
        self._rooms: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def join(self, call_id: str, ws: WebSocket) -> None:
        async with self._lock:
            self._rooms.setdefault(call_id, set()).add(ws)

    async def leave(self, call_id: str, ws: WebSocket) -> None:
        async with self._lock:
            room = self._rooms.get(call_id)
            if room:
                room.discard(ws)
                if not room:
                    self._rooms.pop(call_id, None)

    async def broadcast(self, call_id: str, payload: dict) -> None:
        for ws in list(self._rooms.get(call_id, set())):
            try:
                await ws.send_text(json.dumps(payload, default=str))
            except Exception:  # pragma: no cover - dead socket
                await self.leave(call_id, ws)


hub = CallHub()


@router.websocket("/ws/calls/{call_id}")
async def call_socket(ws: WebSocket, call_id: str, token: str | None = None):
    if not token:
        await ws.close(code=4401)
        return
    try:
        payload = decode_access_token(token)
    except TokenError:
        await ws.close(code=4401)
        return

    async with SessionLocal() as session:
        call = await session.get(Call, call_id)
        user = await session.get(User, payload.get("sub"))
        if not call or not user or call.user_id != user.id:
            await ws.close(code=4404)
            return

    await ws.accept()
    await hub.join(call_id, ws)
    await ws.send_text(
        json.dumps(
            {
                "type": "state",
                "call_id": call_id,
                "status": call.status,
                "takeover_state": call.takeover_state,
                "language": call.language,
            }
        )
    )

    try:
        while True:
            raw = await ws.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                continue
            kind = message.get("type")

            async with SessionLocal() as session:
                call = await session.get(Call, call_id)
                user = await session.get(User, payload.get("sub"))
                if not call or not user or call.user_id != user.id:
                    await ws.close(code=4404)
                    return

                if kind == "transcript":
                    segments = message.get("segments") or []
                    await calls_service.add_segments(session, call, segments)
                    await session.commit()
                    await hub.broadcast(
                        call_id,
                        {
                            "type": "transcript",
                            "call_id": call_id,
                            "segments": segments,
                            "language": call.language,
                        },
                    )

                elif kind == "takeover":
                    result = await calls_service.request_takeover(
                        session,
                        call=call,
                        agent_number=message.get("agent_number"),
                        owner=user,
                    )
                    await session.commit()
                    await hub.broadcast(
                        call_id,
                        {
                            "type": "takeover",
                            "call_id": call_id,
                            "state": call.takeover_state,
                            "supported": result["supported"],
                            "message": result["message"],
                        },
                    )

                elif kind == "end":
                    if call.status not in {"completed", "failed", "blocked", "missed"}:
                        await calls_service.transition(session, call, "completed")
                        await calls_service.finalize_call(session, call, user)
                    await session.commit()
                    await hub.broadcast(
                        call_id,
                        {"type": "state", "call_id": call_id, "status": call.status},
                    )

                elif kind == "ping":
                    await ws.send_text(json.dumps({"type": "pong"}))

    except WebSocketDisconnect:
        pass
    except Exception:  # pragma: no cover - defensive
        logger.exception("live socket failed")
    finally:
        await hub.leave(call_id, ws)
