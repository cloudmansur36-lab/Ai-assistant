# Gemini Live integration (voice only)

> Text reasoning — summaries, intents, knowledge answers — now runs on Freebuff by default
> (`AI_TEXT_PROVIDER=freebuff`, see [FREEBUFF.md](FREEBUFF.md)). A Gemini key is needed **only**
> for the realtime voice conversation, and `live_voice_enabled` reports whether it is set.

## Endpoint and models

- WebSocket: `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=<API_KEY>`
- Models are configuration, never hardcoded in the app:
  - `GEMINI_LIVE_MODEL` (default `gemini-3.8-live`)
  - `GEMINI_REASONING_MODEL` (default `gemini-2.5-flash`)
  - `GEMINI_VOICE` (default `Aoede`)
- The key lives only in the backend/gateway environment (`GEMINI_API_KEY`). The Android client
  never receives it; it only sees `ai_enabled` in `/api/v1/config`.

## Session setup

```json
{
  "setup": {
    "model": "models/gemini-3.8-live",
    "generationConfig": {
      "responseModalities": ["AUDIO"],
      "speechConfig": { "voiceConfig": { "prebuiltVoiceConfig": { "voiceName": "Aoede" } } }
    },
    "systemInstruction": { "parts": [{ "text": "<persona + guardrails + approved knowledge>" }] },
    "inputAudioTranscription": {},
    "outputAudioTranscription": {}
  }
}
```

Audio in: 16 kHz, 16-bit PCM, 20 ms chunks, base64 `realtimeInput.mediaChunks`.
Audio out: 24 kHz PCM chunks (`serverContent.modelTurn.parts[].inlineData`).
Transcriptions arrive on `serverContent.inputTranscription` / `outputTranscription` and are
forwarded to the backend as transcript lines.

## Guardrails in the system instruction

- Introduce yourself as an automated assistant on the first turn and repeat it if the caller asks.
- Never claim to be human; never claim an action (payment, booking, transfer) that was not
  confirmed by the backend.
- Never request or repeat OTPs, PINs, passwords, CVV or full card numbers; if offered, say it is
  not needed and do not transcribe it.
- Only answer factual business questions from approved knowledge entries; otherwise offer a
  callback.
- Speak the caller's language, including mid-sentence switches; keep turns under ~25 seconds.
- End the call politely after the purpose is served.

## Barge-in and turn taking

`serverActivity`/`interrupted` events stop queued output audio immediately. The gateway drops the
output buffer and stops writing AI audio until the next model turn; without this the caller hears
the assistant talk over them.

## Failure paths (no invented summaries)

| Situation | Result |
| --- | --- |
| `GEMINI_API_KEY` empty | `ai_enabled=false`; calls are not AI-answered; app shows the disabled state |
| Setup timeout | Session closed, call marked `failed` (`gemini_setup_timeout`) |
| Quota/401 | Session closed, call marked `failed` (`gemini_auth_error`) |
| Summarisation fails | Deterministic heuristic summary stored with `summary_source="heuristic"` and low confidence; UI labels it |

## Model lifecycle

Model IDs change. Keep them in environment variables, check the current Live model list in AI
Studio before deployment, and update `GEMINI_LIVE_MODEL` — no code change or app release needed.
Deprecated models fail loudly at setup rather than silently falling back.
