# API v1

Base URL: `https://<api-host>/api/v1` (local: `http://localhost:8000/api/v1`).
All responses are JSON. Errors use one envelope:

```json
{ "error": { "code": "not_found", "message": "Call not found", "details": null } }
```

Auth: `Authorization: Bearer <access_token>`. Access tokens live 30 minutes; refresh tokens
rotate on every use and are stored hashed. Rate limit: `RATE_LIMIT_PER_MINUTE` per IP (default
120), `429` with `Retry-After`.

## Health & config

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | liveness |
| GET | `/health/ready` | DB check, 503 when unavailable |
| GET | `/ai/status` | `enabled`, `mode`, `provider` (freebuff/gemini/none), models — never keys |
| GET | `/config/public` | greeting, `ai_enabled`, `ai_provider`, `live_voice_enabled`, telephony provider |

## Auth

| Method | Path | Body |
| --- | --- | --- |
| POST | `/auth/register` | `{email, password, name?, phone?}` → `{access_token, refresh_token, ...}` (201) |
| POST | `/auth/login` | `{email, password}` → token pair |
| POST | `/auth/refresh` | `{refresh_token}` → rotated pair |
| POST | `/auth/logout` | `{refresh_token}` → invalidates that token |
| POST | `/auth/firebase` | `{id_token}` → token pair (503 when Firebase is unconfigured) |
| POST | `/auth/phone/request` | `{phone}` → sends OTP (dev code only in development/test) |
| POST | `/auth/phone/verify` | `{phone, code}` |

## Users, devices, knowledge, privacy

| Method | Path | Notes |
| --- | --- | --- |
| GET/PATCH | `/users/me` | profile, agent name/voice, languages, timezone |
| GET | `/users/languages` | supported languages with labels |
| GET/POST | `/devices` | register device + FCM token |
| PATCH/DELETE | `/devices/{id}` | update / unregister |
| POST | `/devices/{id}/heartbeat` | last-seen + capability refresh |
| GET/POST | `/knowledge` | approved business facts |
| DELETE | `/knowledge/{id}` | remove entry |
| GET | `/privacy/export` | full JSON export of the owner's data |
| POST | `/privacy/delete?confirm=true` | irreversible account + data deletion (audited) |

## Rules & screening

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/rules/modes` | mode ids, labels, whether carrier action is needed |
| GET/POST | `/rules` | list / create rule |
| PATCH/DELETE | `/rules/{id}` | update / delete |
| GET/POST | `/contacts` | VIP / blocked contacts |
| PATCH/DELETE | `/contacts/{id}` | update / delete |
| POST | `/screening/decision` | `{number, is_contact, is_vip, is_blocked, local_hour, weekday}` → `{action, reason, requires_carrier_action, rule_id}` |
| GET | `/screening/cache` | rule + contact snapshot for offline use |

## Calls

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/calls` | paginated history: `page`, `page_size`, `status`, `q`; numbers masked in list |
| GET | `/calls/{id}` | full detail |
| PATCH | `/calls/{id}` | notes, callback flag |
| GET | `/calls/{id}/transcript` | transcript lines |
| POST | `/calls/{id}/transcript` | append lines (app/gateway) |
| POST | `/calls/{id}/summary` | (re)generate; `source` is `gemini` or `heuristic` |
| POST | `/calls/{id}/takeover` | `{agent_number?}` → `{takeover_state, message}`; `bridged` only after provider confirmation |
| POST | `/calls/{id}/end` | end an active call |
| DELETE | `/calls/{id}` | delete one call + transcript |
| GET | `/analytics/overview` | counts, minutes, AI share, callbacks, top intents |

## Telephony

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/telephony/providers` | adapters and availability |
| GET | `/telephony/capabilities` | features of the active provider |
| POST | `/telephony/webhook/{provider}` | provider → RobinX, HMAC-verified; 401 on bad signature |
| GET | `/telephony/calls/{id}/status` | live provider status |
| POST | `/telephony/provision`, `/telephony/configure-route` | provider-side setup, returns `action_required` when a manual step is needed |

## Billing & notifications

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/billing/plans`, `/billing/subscription`, `/billing/usage`, `/billing/invoices` | manual mode reports zero charges honestly |
| POST | `/billing/checkout` | Razorpay order; 503 without keys |
| POST | `/billing/webhook/razorpay` | signature verified |
| POST | `/billing/cancel` | cancel subscription |
| GET | `/notifications`, `/notifications/digest` | in-app notifications |
| POST | `/notifications/{id}/read`, `/notifications/read-all`, `/notifications/digest/push` | |

## Internal (gateway → backend)

Requires `X-Service-Token: $INTERNAL_SERVICE_TOKEN`; not reachable from the app.

| Method | Path |
| --- | --- |
| GET | `/internal/sessions/{call_id}/bootstrap` |
| POST | `/internal/calls/{call_id}/transcript` |
| POST | `/internal/calls/{call_id}/ai-seconds` |
| POST | `/internal/calls/{call_id}/finalize` |

## Admin (owner only, served under `/api/v1/admin`)

`/overview`, `/users`, `/users/{id}/suspend`, `/devices`, `/calls`, `/calls/{id}/transcript`,
`/audit`, `/abuse`, `/usage`, `/retention/run`, `/rules`, `/notifications`.

Transcript access requires `?purpose=` (min 10 chars) and writes an `audit_logs` row naming the
owner, the call and the stated purpose. List endpoints mask numbers and never include transcripts
or recording URLs.

## `/admin` UI

`GET /admin` serves the built dashboard (`admin-web/dist`). It calls the same API with the owner's
token stored in memory; it never holds provider keys.
