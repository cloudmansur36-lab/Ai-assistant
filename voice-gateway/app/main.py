"""RobinX AI voice gateway.

A long-lived, media-oriented service: one WebSocket per call, held open for the
duration of the conversation. This is intentionally NOT a request/response API —
Cloud Run must run it with a minimum instance count, session affinity and no
short request timeout (see infrastructure/terraform and docs/DEPLOYMENT.md).
"""
from __future__ import annotations

import asyncio
import hmac
import logging

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from app.backend_client import BackendClient, BackendError
from app.config import settings
from app.gemini.live import GeminiLiveSession, LiveConfig
from app.providers.base import get_adapter
from app.sessions.runner import SessionRunner
from app.sessions.state import CallSession, SessionState

logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
logger = logging.getLogger("robinx.gateway")

app = FastAPI(title="RobinX AI Voice Gateway", version="1.0.0")
backend = BackendClient(
    base_url=settings.backend_base_url, service_token=settings.internal_service_token
)

# Live sessions by call_id, for control calls and dashboards.
SESSIONS: dict[str, SessionRunner] = {}


def _authorised(token: str | None) -> bool:
    if not token:
        return False
    return hmac.compare_digest(token, settings.internal_service_token)


@app.get("/healthz")
async def healthz():
    return {
        "status": "ok",
        "service": "voice-gateway",
        "env": settings.env,
        "gemini_configured": settings.gemini_enabled,
        "active_sessions": len(SESSIONS),
    }


@app.get("/readyz")
async def readyz():
    checks = {"gemini": "configured" if settings.gemini_enabled else "unconfigured"}
    return {"ready": True, "checks": checks, "active_sessions": len(SESSIONS)}


@app.get("/v1/sessions/{call_id}")
async def session_status(call_id: str):
    runner = SESSIONS.get(call_id)
    if not runner:
        return JSONResponse(status_code=404, content={"error": {"code": "not_found"}})
    return runner.snapshot()


@app.post("/v1/sessions/{call_id}/pause")
async def pause_session(call_id: str, token: str = Query(default="")):
    if not _authorised(token):
        return JSONResponse(status_code=401, content={"error": {"code": "unauthorized"}})
    runner = SESSIONS.get(call_id)
    if not runner:
        return JSONResponse(status_code=404, content={"error": {"code": "not_found"}})
    await runner.pause_ai()
    return {"call_id": call_id, "state": runner.session.state.value, "ai_audio": "stopped"}


@app.post("/v1/sessions/{call_id}/end")
async def end_session(call_id: str, token: str = Query(default="")):
    if not _authorised(token):
        return JSONResponse(status_code=401, content={"error": {"code": "unauthorized"}})
    runner = SESSIONS.get(call_id)
    if not runner:
        return JSONResponse(status_code=404, content={"error": {"code": "not_found"}})
    await runner.stop(reason="control_end")
    SESSIONS.pop(call_id, None)
    return {"call_id": call_id, "state": "ended"}


@app.websocket("/v1/sessions/{call_id}/media")
async def media_socket(
    ws: WebSocket,
    call_id: str,
    token: str | None = Query(default=None),
    provider: str | None = Query(default=None),
):
    """Telephony media stream endpoint.

    The provider (or SIP bridge) connects here and streams audio frames. Frames
    are JSON text in every supported vendor format; the adapter selected by
    `provider` owns the framing and codec.
    """
    if not _authorised(token):
        await ws.close(code=4401)
        return

    provider_name = provider or settings.telephony_provider
    try:
        adapter = get_adapter(provider_name)
    except ValueError as exc:
        await ws.close(code=4400)
        logger.error("bad provider adapter: %s", exc)
        return

    try:
        bootstrap = await backend.bootstrap(call_id)
    except BackendError as exc:
        logger.error("bootstrap failed for %s: %s", call_id, exc)
        await ws.close(code=4503)
        return

    if not settings.gemini_enabled:
        # Without a Live key we cannot host a conversation. Never fake one.
        await ws.close(code=4503)
        logger.error("GEMINI_API_KEY is not configured; refusing media session")
        return

    await ws.accept()
    session = CallSession(call_id=call_id, provider=provider_name)

    async def send_frame(frame: str) -> None:
        await ws.send_text(frame)

    gemini = GeminiLiveSession(
        config=LiveConfig(
            api_key=settings.gemini_api_key or "",
            url=settings.gemini_ws_url,
            model=settings.gemini_live_model,
            voice=bootstrap.get("voice") or settings.gemini_voice,
            sample_rate_in=settings.gemini_input_sample_rate,
            sample_rate_out=settings.gemini_output_sample_rate,
            language_code=bootstrap.get("language_code") or "en-IN",
        ),
        system_instruction=bootstrap.get("system_instruction") or "",
        on_audio=lambda pcm: runner.handle_gemini_audio(pcm),
        on_transcript=lambda speaker, text: runner.handle_transcript(speaker, text),
        on_tool_call=lambda call: runner.handle_tool_call(call),
        on_interrupt=lambda: runner.handle_interrupt(),
    )

    runner = SessionRunner(
        session=session,
        adapter=adapter,
        gemini=gemini,
        backend=backend,
        send_frame=send_frame,
        input_rate=settings.gemini_input_sample_rate,
        vad_threshold=settings.vad_threshold,
        flush_seconds=settings.transcript_flush_seconds,
        greeting=bootstrap.get("greeting") or settings.agent_greeting,
        max_seconds=settings.max_session_seconds,
    )
    SESSIONS[call_id] = runner
    logger.info("session %s started provider=%s", call_id, provider_name)

    try:
        await runner.start()
    except Exception as exc:
        logger.exception("session %s failed to start", call_id)
        await runner.fail(str(exc))
        SESSIONS.pop(call_id, None)
        await ws.close(code=1011)
        return

    try:
        while True:
            frame = await ws.receive_text()
            await runner.handle_provider_frame(frame)
            if session.state in {SessionState.ENDED, SessionState.FAILED}:
                break
    except WebSocketDisconnect:
        logger.info("provider disconnected for %s", call_id)
    except Exception:
        logger.exception("media loop failed for %s", call_id)
    finally:
        await runner.stop(reason="socket_closed")
        SESSIONS.pop(call_id, None)


@app.on_event("shutdown")
async def _shutdown() -> None:
    for call_id, runner in list(SESSIONS.items()):
        try:
            await asyncio.wait_for(runner.stop(reason="gateway_shutdown"), timeout=5)
        except Exception:  # pragma: no cover
            logger.warning("failed to close session %s on shutdown", call_id)
        SESSIONS.pop(call_id, None)
    await backend.aclose()
