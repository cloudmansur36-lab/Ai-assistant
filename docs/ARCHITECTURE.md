# Architecture

## Services

```
┌────────────────┐        HTTPS/JSON        ┌──────────────────┐
│  Android app   │ ───────────────────────▶ │   FastAPI backend │
│ (Kotlin/Compose)│ ◀─────────────────────── │  auth, rules,     │
│  Room + WorkMgr│        FCM push          │  calls, billing   │
└──────┬─────────┘                          └───┬─────────┬────┘
       │ CallScreeningService                   │         │
       │ (allow / reject / reject-to-forward)   │         │
       │                                        │         │ admin-web/dist
┌──────▼─────────┐   PSTN + media stream   ┌────▼─────┐   ▼
│ Telephony      │ ──────────────────────▶ │ Voice    │  /admin
│ (Exotel/…/SIP) │ ◀────────────────────── │ gateway  │
└────────────────┘    8 kHz/16 kHz PCM      └────┬─────┘
                                                 │ WSS
                                            ┌────▼─────┐
                                            │ Gemini   │
                                            │ Live API │
                                            └──────────┘
```

- **Android app** — screening decisions, offline call history, AI/rules/privacy settings.
- **Backend** — the only service that holds credentials, the database and business rules.
- **Voice gateway** — long-lived WebSocket process; one session per call; converts audio and
  drives Gemini Live. It never touches the database directly; it reports through internal
  endpoints authenticated with `X-Service-Token`.
- **Telephony provider** — chosen by `TELEPHONY_PROVIDER`; `sandbox` is a local adapter that
  performs no PSTN actions.

## Call flows

### Inbound, AI-answered (forwarded)

1. Carrier forwards to the RobinX number.
2. Provider POSTs a webhook; the backend verifies the HMAC signature and creates a `Call` row
   with `provider_call_id` and state `ringing` → `ai_active`.
3. The backend returns the media-stream URL (`MEDIA_STREAM_PUBLIC_URL`) and a per-call token.
4. The gateway opens a WebSocket to the provider, decodes frames, resamples, and streams to
   Gemini Live. Gemini audio is encoded back to the provider format.
5. Transcript lines are POSTed to the backend's internal endpoint as they arrive
   (`assistant` / `caller`, with `start_ms`).
6. On hangup the backend finalises duration, runs summarisation (Gemini or heuristic fallback),
   sets intent/urgency/callback, notifies the owner, and emits a Pub/Sub event.

### Inbound, screened on device

`RobinXScreeningService` → `POST /api/v1/screening/decision` with the caller number, contact/VIP
flags and local time. The backend evaluates `CallRulesEngine` and answers with
`action` (`allow`, `block`, `forward`, `ring`) plus `reason`. When the answer is `forward` and no
cloud number is configured, the app allows the call to ring and notifies the owner instead.

### Take-over

`POST /api/v1/calls/{id}/takeover` asks the provider to bridge the live call to your number. The
response carries `takeover_state`; `bridged` only appears after the provider confirms. A
provider without bridge support returns `unsupported`, never a fake success.

## Data and tenancy

Single owner by design: `SINGLE_OWNER=true` promotes every account to owner. All rows still carry
`user_id` and every query is scoped by the authenticated subject, so multi-user support would be
a policy change rather than a schema change.

## Failure behaviour

| Failure | Behaviour |
| --- | --- |
| Gemini key missing / handshake fails | Session closes with an audible fallback message; call marked `failed` with reason; no summary invented |
| Provider webhook signature invalid | 401, no call row created |
| Gateway cannot reach backend | Retries with backoff, then closes the call and records `gateway_unavailable` |
| Device offline | App uses Room cache; screening falls back to local rules engine |
| Database unavailable | 503 from readiness probe; Cloud Run stops routing traffic |

## Choices and why

- **SQLite by default** — a personal deployment needs no database bill; `DATABASE_URL` switches
  to Postgres with no code change.
- **Alembic instead of `create_all`** — upgrades must be reviewable and reversible.
- **First-party JWT** — no vendor lock-in; Firebase ID tokens are accepted when configured
  (`google-auth` is already a dependency), so Google sign-in can be added without a rewrite.
- **Gateway separate from API** — audio needs a warm process, WebSockets and no CPU throttling;
  the API needs to scale to zero.
