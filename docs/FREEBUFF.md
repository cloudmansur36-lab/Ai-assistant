# Freebuff as the AI provider

RobinX uses **Freebuff** for all text reasoning by default, replacing the Gemini API key for
summaries, intent extraction and knowledge answers.

```
AI_TEXT_PROVIDER=freebuff            # freebuff | gemini | none
FREEBUFF_API_KEY=<your key>          # server-side only
FREEBUFF_API_BASE=https://freebuff.com/api/v1/paid
FREEBUFF_MODEL=google/gemini-2.5-flash
```

Get a key at <https://freebuff.com/account/api> (Desktop: Account → Developer API). It is billed
to your account, so it belongs in Secret Manager or `backend/.env` — never in the app, git or chat.

## What Freebuff does here

| Task | Provider | Notes |
| --- | --- | --- |
| Call summary, intent, urgency, callback flag | Freebuff | `POST {base}/chat/completions`, JSON mode |
| Follow-up extraction (appointments, callbacks) | Freebuff | same endpoint |
| Answering a question from approved knowledge entries | Freebuff | returns `NOT_IN_KNOWLEDGE` when unknown |
| Live voice conversation | **not Freebuff** | needs a realtime audio API (Gemini Live) |
| Offline fallback summary | none | deterministic, labelled `summary_source="heuristic"` |

The API is OpenAI-compatible, so the client sends `Authorization: Bearer <key>`, a
`messages` array, `response_format={"type":"json_object"}` and parses `choices[0].message.content`.
If a deployment serves the OpenAI path with a `/v1` prefix, the client retries once on 404.
Model ids are provider-prefixed (e.g. `google/gemini-2.5-flash`, `openai/gpt-5.1`); list what your
key can use with `GET {base}/models` and set `FREEBUFF_MODEL` accordingly.

## Why voice still needs a realtime provider

Freebuff serves **chat completions** — text in, text out. A phone call needs streaming audio both
ways: audio in, speech out, with interruption handling and sub-second latency. That requires a
realtime audio model (Gemini Live over its WebSocket, or an equivalent), which Freebuff's API does
not expose.

So the split is honest and explicit:

- `ai_enabled` / `ai_provider` in `/api/v1/config/public` describe the **text** provider.
- `live_voice_enabled` is `true` only when a realtime key (`GEMINI_API_KEY`) is also configured.
- The Android AI screen shows both states separately; it never claims live answering works when
  only text AI is configured.

If you want to avoid Gemini entirely, the honest options are: (a) run without AI answering and use
screening + summaries, or (b) use another realtime audio provider and implement its adapter in
`voice-gateway/app/gemini/live.py`'s place.

## Failure behaviour

| Condition | Result |
| --- | --- |
| `FREEBUFF_API_KEY` missing | `ai_provider: none`, heuristic summaries only |
| HTTP 401/429/500 | logged, heuristic summary labelled `heuristic`, call still saved |
| Malformed JSON / empty content | heuristic summary, no invented facts |
| Key removed at runtime | next request reports `provider: none` (no restart needed) |

## Tests

`backend/tests/test_freebuff.py` uses a fake HTTP client: it asserts the request shape (bearer
header, JSON mode, model), the 404→`/v1/chat/completions` retry, fenced-JSON parsing, the
`NOT_IN_KNOWLEDGE` refusal, and that a missing key or a failed request degrades to a labelled
heuristic summary.
