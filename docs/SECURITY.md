# Security & privacy

## Secrets

| Secret | Where | Never |
| --- | --- | --- |
| `SECRET_KEY` | env / Secret Manager | in code, logs, app |
| `GEMINI_API_KEY` | backend + gateway env | in the Android app, git, chat |
| Telephony credentials | Secret Manager | client code |
| `INTERNAL_SERVICE_TOKEN` | backend + gateway | the app |
| Razorpay secrets | Secret Manager | client code, CI logs |
| Signing keystore | your machine / CI secret | repo |

Startup refuses `ENV=production` with the default `SECRET_KEY`. `.env` is git-ignored; `.env.example`
contains no real values. Passwords are hashed with scrypt; refresh tokens are stored only as
SHA-256 hashes and rotate on every refresh (reuse of an old token revokes the family).

## Transport and headers

- TLS everywhere; the Android client pins `https`/`wss` and sets `usesCleartextTraffic="false"`.
- CORS is an explicit allowlist (`CORS_ORIGINS`), not `*`, and credentials are not wildcarded.
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, HSTS in production.

## Authorization

- Single owner: `SINGLE_OWNER=true` promotes accounts to owner, but every query is still scoped by
  `user_id` from the token subject — no endpoint accepts a user id from the client.
- Admin endpoints require owner role; suspension and retention runs are audit-logged.
- Internal endpoints require `X-Service-Token`, compared in constant time.

## Call recordings and transcripts

- Recording is **off** by default and requires `RECORDING_CONSENT_REQUIRED=true` to stay on. The
  assistant informs the caller; the app's Privacy screen states the same.
- Audio is stored in a private bucket with a 180-day lifecycle rule; access is via short-lived
  signed URLs only.
- Transcripts are text; the summary carries its provenance (`gemini` / `heuristic`).
- Abuse controls: transcript access needs a stated purpose and is audited; `/admin/abuse` surfaces
  unusual access.

## Data minimisation in the AI prompt

The assistant is instructed to never request OTPs, PINs, passwords, CVV, full card numbers or
account credentials, and the backend redacts those patterns from stored transcript lines. Only
approved knowledge entries are placed in the system instruction; callers cannot inject
instructions because their speech arrives as audio/transcript data, not system text.

## Android specifics

- No `AccessibilityService` abuse, no overlay tricks, no SMS/call interception beyond the
  documented screening role and `READ_CALL_LOG`.
- Tokens live in `EncryptedSharedPreferences`; the Room database is app-private and excluded from
  backup/transfer (`data_extraction_rules.xml`).
- The app never sends USSD/MMI codes and never claims carrier forwarding is active on its own.

## Threat notes

| Risk | Mitigation |
| --- | --- |
| Webhook forgery | HMAC over raw body, per-provider secret, replay-safe ids |
| Token theft | short access lifetime, rotating refresh, device registration, revoke-all on password change |
| Prompt injection via caller speech | audio/transcript only, allowlisted knowledge, no tool invocation without backend confirmation |
| Scraping the API | per-IP rate limit, auth required, masked list payloads |
| Log leakage | structured logs exclude tokens, phone numbers are masked, no bodies of auth endpoints |
