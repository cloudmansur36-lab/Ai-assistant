"""Call session runner: bridges provider media <-> Gemini Live <-> backend.

Concurrency model (one task per call, one per direction):
  * inbound  : provider frames -> adapter -> PCM16 16 kHz -> Gemini
  * outbound : Gemini PCM24k -> adapter -> provider frames
  * flush    : transcript buffered and pushed to the backend periodically

The runner is deliberately transport-agnostic: `send_frame` is any coroutine
that writes one provider frame, which makes the whole pipeline testable without
WebSockets or a live Gemini key.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable

from app.audio.codec import pcm16_rms
from app.backend_client import BackendClient, BackendError
from app.providers.base import MediaAdapter
from app.sessions.state import CallSession, InvalidTransition, SessionState

logger = logging.getLogger(__name__)

SendFrame = Callable[[str], Awaitable[None]]


class SessionRunner:
    def __init__(
        self,
        *,
        session: CallSession,
        adapter: MediaAdapter,
        gemini,
        backend: BackendClient,
        send_frame: SendFrame,
        input_rate: int = 16000,
        vad_threshold: float = 0.06,
        flush_seconds: float = 4.0,
        greeting: str = "",
        max_seconds: int = 1800,
    ):
        self.session = session
        self.adapter = adapter
        self.gemini = gemini
        self.backend = backend
        self.send_frame = send_frame
        self.input_rate = input_rate
        self.vad_threshold = vad_threshold
        self.flush_seconds = flush_seconds
        self.greeting = greeting
        self.max_seconds = max_seconds

        self._segments: list[dict] = []
        self._seq = 0
        self._segment_start_ms = 0
        self._started_monotonic = time.monotonic()
        self._active_seconds = 0.0
        self._active_since: float | None = None
        self._flush_task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self.events: list[dict] = []
        self.used_fallback = False

    # ---- lifecycle --------------------------------------------------------
    async def start(self) -> None:
        self.session.transition(SessionState.CONNECTING)
        await self.gemini.connect()
        ready = await self.gemini.wait_ready(timeout=12.0)
        if not ready:
            # A Live session that never completes setup cannot hold a caller.
            self.session.last_error = "gemini_setup_timeout"
            self.session.transition(SessionState.FAILED)
            await self.gemini.close()
            raise RuntimeError("Gemini Live setup did not complete")

        self.session.transition(SessionState.ACTIVE)
        self._active_since = time.monotonic()
        self._flush_task = asyncio.create_task(self._periodic_flush())

        if self.greeting:
            await self.gemini.send_text(
                f"[CALL_CONNECTED] Speak your greeting now, exactly once: {self.greeting}"
            )

    async def greet(self) -> None:
        await self.start()

    async def stop(self, *, reason: str | None = None) -> None:
        if self._flush_task:
            self._flush_task.cancel()
        self._accumulate_active()
        try:
            if self.session.state not in {SessionState.ENDED, SessionState.FAILED}:
                self.session.transition(SessionState.ENDED)
        except InvalidTransition:
            logger.warning("invalid stop transition from %s", self.session.state.value)
            self.session.ended_at = self.session.ended_at
        await self.flush_transcript()
        try:
            await self.backend.push_ai_seconds(self.session.call_id, self.session.ai_seconds)
            await self.backend.finalize(self.session.call_id)
        except BackendError as exc:
            logger.warning("backend finalise failed for %s: %s", self.session.call_id, exc)
        await self.gemini.close()
        logger.info(
            "session %s ended state=%s duration=%.1fs in=%d out=%d reason=%s",
            self.session.call_id,
            self.session.state.value,
            self.session.duration_seconds,
            self.session.audio_in_frames,
            self.session.audio_out_frames,
            reason or "normal",
        )

    async def fail(self, reason: str) -> None:
        self.session.last_error = reason
        if self.session.state not in {SessionState.ENDED, SessionState.FAILED}:
            try:
                self.session.transition(SessionState.FAILED)
            except InvalidTransition:
                pass
        await self.stop(reason=reason)

    # ---- inbound (caller audio) ------------------------------------------
    async def handle_provider_frame(self, raw: str) -> None:
        event = self.adapter.parse(raw)
        if event is None:
            return
        if event.kind == "media" and event.payload:
            if not self.session.accepts_audio:
                return
            self.session.audio_in_frames += 1
            pcm = self.adapter.to_gemini_input(event.payload, target_rate=self.input_rate)
            # Barge-in: loud caller speech while the model is talking means the
            # model must stop; Gemini's own VAD handles most of it, this is a
            # deterministic safety net.
            if pcm16_rms(pcm) > self.vad_threshold and self.session.audio_out_frames:
                await self.gemini.interrupt()
            await self.gemini.send_audio(pcm)
        elif event.kind == "stop":
            await self.stop(reason="provider_stop")

    async def handle_dtmf(self, digit: str) -> None:
        if digit == "0":
            await self.pause_ai()

    # ---- outbound (AI audio) ---------------------------------------------
    async def handle_gemini_audio(self, pcm24k: bytes) -> None:
        if not self.session.accepts_ai_audio:
            return
        wire = self.adapter.from_gemini_output(pcm24k, source_rate=24000)
        if len(wire) < 2:
            return
        # Re-chunk to 20 ms so provider jitter buffers stay smooth.
        frame_size = int(self.adapter.sample_rate * 0.02)
        if self.adapter.codec == "mulaw":
            step = frame_size
        else:
            step = frame_size * 2
        for i in range(0, len(wire), step):
            await self.send_frame(self.adapter.encode_outbound(wire[i : i + step]))
            self.session.audio_out_frames += 1

    # ---- transcripts ------------------------------------------------------
    async def handle_transcript(self, speaker: str, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        elapsed_ms = int((time.monotonic() - self._started_monotonic) * 1000)
        self._segments.append(
            {
                "seq": self._seq,
                "speaker": speaker,
                "text": text,
                "start_ms": self._segment_start_ms,
                "end_ms": elapsed_ms,
                "is_final": True,
            }
        )
        self._seq += 1
        self._segment_start_ms = elapsed_ms
        self.session.segments_written = self._seq

    async def flush_transcript(self) -> None:
        if not self._segments:
            return
        batch, self._segments = self._segments, []
        try:
            await self.backend.push_transcript(self.session.call_id, batch)
        except BackendError as exc:
            # Re-queue so a transient backend error does not lose the transcript.
            self._segments = batch + self._segments
            logger.warning("transcript flush failed (%s); will retry", exc)

    async def _periodic_flush(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.flush_seconds)
                await self.flush_transcript()
                if self.session.duration_seconds > self.max_seconds:
                    await self.stop(reason="max_duration")
                    return
        except asyncio.CancelledError:
            return

    # ---- take-over --------------------------------------------------------
    async def pause_ai(self) -> None:
        """Stop AI audio before a human takes over. Transfer is done by the
        backend/provider; the gateway only guarantees audio stops."""
        self._accumulate_active()
        try:
            self.session.transition(SessionState.AI_STOPPED)
        except InvalidTransition:
            return
        await self.flush_transcript()

    async def mark_transferred(self, method: str) -> None:
        self.session.takeover_method = method
        try:
            self.session.transition(SessionState.TRANSFERRING)
            self.session.transition(SessionState.TRANSFERRED)
        except InvalidTransition:
            return

    # ---- tool calls -------------------------------------------------------
    async def handle_tool_call(self, call: dict) -> dict:
        name = call.get("name")
        args = call.get("args") or {}
        self.events.append({"type": "tool_call", "name": name, "args": args})
        if name == "record_message":
            return {"status": "recorded", "note": "Message saved for the owner."}
        if name == "collect_appointment":
            return {"status": "recorded", "note": "Appointment request saved for the owner."}
        if name == "answer_from_knowledge":
            return {"status": "unavailable", "note": "Knowledge lookup is not available on this call."}
        if name == "escalate_to_owner":
            return {"status": "escalated", "note": "The owner will be notified."}
        return {"status": "unsupported", "note": f"Unknown tool {name}"}

    async def handle_interrupt(self) -> None:
        self.events.append({"type": "interrupted"})

    # ---- accounting -------------------------------------------------------
    def _accumulate_active(self) -> None:
        if self._active_since is not None:
            self._active_seconds += time.monotonic() - self._active_since
            self._active_since = None
            self.session.ai_seconds = round(self._active_seconds, 2)

    def snapshot(self) -> dict:
        data = self.session.snapshot()
        data["events"] = self.events
        data["pending_segments"] = len(self._segments)
        return data
