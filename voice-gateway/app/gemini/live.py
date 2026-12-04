"""Gemini Live (BidiGenerateContent) WebSocket bridge.

Protocol summary (v1beta):
  connect  wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=…
  send     {"setup": {...}}                      exactly once, first
  send     {"realtimeInput": {"audio": {"data": b64, "mimeType": "audio/pcm;rate=16000"}}}
  send     {"realtimeInput": {"video": …}} / {"clientContent": {"turns": [...]}}
  send     {"toolResponse": {"functionResponses": [...]}}
  recv     {"setupComplete": {}}, {"serverContent": {"modelTurn": {...}}},
           {"serverContent": {"inputTranscription"/"outputTranscription": {...}}},
           {"serverContent": {"interrupted": true}}, {"toolCall": {...}}, {"goAway": {...}}

Handlers are injected so the pipeline is testable without network access.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)

AudioHandler = Callable[[bytes], Awaitable[None]]
TextHandler = Callable[[str, str], Awaitable[None]]  # (speaker, text)
ToolHandler = Callable[[dict], Awaitable[dict]]  # (toolCall) -> toolResponse
InterruptHandler = Callable[[], Awaitable[None]]
StateHandler = Callable[[str, dict], Awaitable[None]]


@dataclass
class LiveConfig:
    api_key: str
    url: str
    model: str
    voice: str
    sample_rate_in: int = 16000
    sample_rate_out: int = 24000
    language_code: str = "en-IN"


class GeminiLiveSession:
    """One Live session bound to one phone call."""

    def __init__(
        self,
        *,
        config: LiveConfig,
        system_instruction: str,
        on_audio: AudioHandler,
        on_transcript: TextHandler,
        on_tool_call: ToolHandler | None = None,
        on_interrupt: InterruptHandler | None = None,
        on_state: StateHandler | None = None,
        connect=None,
    ):
        self.config = config
        self.system_instruction = system_instruction
        self.on_audio = on_audio
        self.on_transcript = on_transcript
        self.on_tool_call = on_tool_call
        self.on_interrupt = on_interrupt
        self.on_state = on_state
        self._connect = connect
        self._ws = None
        self._reader: asyncio.Task | None = None
        self.ready = asyncio.Event()
        self.closed = False
        self.turn_count = 0

    # ---- connection -------------------------------------------------------
    def _url(self) -> str:
        separator = "&" if "?" in self.config.url else "?"
        return f"{self.config.url}{separator}key={self.config.api_key}"

    def setup_message(self) -> dict:
        return {
            "setup": {
                "model": f"models/{self.config.model}",
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "voiceConfig": {
                            "prebuiltVoiceConfig": {"voiceName": self.config.voice}
                        },
                        "languageCode": self.config.language_code,
                    },
                    "temperature": 0.7,
                },
                "systemInstruction": {"parts": [{"text": self.system_instruction}]},
                "inputAudioTranscription": {},
                "outputAudioTranscription": {},
                "realtimeInputConfig": {
                    "automaticActivityDetection": {
                        "disabled": False,
                        "startOfSpeechSensitivity": "START_SENSITIVITY_MEDIUM",
                        "endOfSpeechSensitivity": "END_SENSITIVITY_LOW",
                        "prefixPaddingMs": 40,
                        "silenceDurationMs": 550,
                    }
                },
                "contextWindowCompression": {"slidingWindow": {"targetTokens": 24000}},
            }
        }

    async def connect(self) -> None:
        if self._connect is not None:
            self._ws = await self._connect(self._url())
        else:  # pragma: no cover - requires network
            import websockets

            self._ws = await websockets.connect(
                self._url(), max_size=16 * 1024 * 1024, ping_interval=20, ping_timeout=20
            )
        await self._ws.send(json.dumps(self.setup_message()))
        self._reader = asyncio.create_task(self._read_loop())

    async def wait_ready(self, timeout: float = 10.0) -> bool:
        try:
            await asyncio.wait_for(self.ready.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            logger.warning("gemini setup did not complete within %ss", timeout)
            return False

    # ---- outbound ---------------------------------------------------------
    async def send_audio(self, pcm16: bytes) -> None:
        if self.closed or not pcm16:
            return
        await self._ws.send(
            json.dumps(
                {
                    "realtimeInput": {
                        "audio": {
                            "data": base64.b64encode(pcm16).decode("ascii"),
                            "mimeType": f"audio/pcm;rate={self.config.sample_rate_in}",
                        }
                    }
                }
            )
        )

    async def send_text(self, text: str, *, turn_complete: bool = True) -> None:
        await self._ws.send(
            json.dumps(
                {
                    "clientContent": {
                        "turns": [{"role": "user", "parts": [{"text": text}]}],
                        "turnComplete": turn_complete,
                    }
                }
            )
        )

    async def send_tool_response(self, responses: list[dict]) -> None:
        await self._ws.send(
            json.dumps({"toolResponse": {"functionResponses": responses}})
        )

    async def interrupt(self) -> None:
        """Signals barge-in; the model stops the current utterance."""
        try:
            await self._ws.send(json.dumps({"realtimeInput": {"activityStart": {}}}))
        except Exception:  # pragma: no cover - best effort
            pass

    # ---- inbound ----------------------------------------------------------
    async def _read_loop(self) -> None:
        try:
            async for raw in self._ws:
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="ignore")
                await self._handle(raw)
                if self.closed:
                    break
        except asyncio.CancelledError:  # pragma: no cover
            raise
        except Exception as exc:  # pragma: no cover - transport error
            logger.warning("gemini socket closed: %s", exc)
        finally:
            if not self.closed:
                self.closed = True
                if self.on_state:
                    await self.on_state("gemini_closed", {})

    async def _handle(self, raw: str) -> None:
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            return

        if "setupComplete" in message:
            self.ready.set()
            if self.on_state:
                await self.on_state("gemini_ready", message)
            return

        if "goAway" in message:
            logger.info("gemini goAway: %s", message["goAway"])
            if self.on_state:
                await self.on_state("gemini_go_away", message["goAway"])
            return

        if "toolCall" in message:
            call = message["toolCall"]
            responses = []
            if self.on_tool_call:
                for item in call.get("functionCalls", []):
                    result = await self.on_tool_call(item)
                    responses.append({"id": item.get("id"), "response": result})
            if responses:
                await self.send_tool_response(responses)
            return

        content = message.get("serverContent")
        if not content:
            return

        if content.get("interrupted"):
            if self.on_interrupt:
                await self.on_interrupt()

        if content.get("inputTranscription"):
            text = content["inputTranscription"].get("text", "")
            if text:
                await self.on_transcript("caller", text)

        if content.get("outputTranscription"):
            text = content["outputTranscription"].get("text", "")
            if text:
                await self.on_transcript("assistant", text)

        turn = content.get("modelTurn")
        if turn:
            for part in turn.get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data")
                if not inline:
                    continue
                data = inline.get("data")
                if not data:
                    continue
                try:
                    await self.on_audio(base64.b64decode(data))
                except (ValueError, TypeError):
                    logger.warning("bad inline audio chunk")

        if content.get("turnComplete"):
            self.turn_count += 1

    # ---- teardown ---------------------------------------------------------
    async def close(self) -> None:
        self.closed = True
        if self._reader:
            self._reader.cancel()
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:  # pragma: no cover
                pass
