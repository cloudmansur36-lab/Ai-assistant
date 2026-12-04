# Testing

## What runs in this repository

| Suite | Command | Status here |
| --- | --- | --- |
| Backend unit/integration | `cd backend && ../.venv/bin/python -m pytest -q` | 37 passed |
| Voice gateway | `cd voice-gateway && ../.venv/bin/python -m pytest -q` | 33 passed |
| Admin UI typecheck + build | `cd admin-web && npm run build` | passes |
| Android unit tests | `cd android && ./gradlew :app:testDebugUnitTest` | not run — no JDK/Android SDK in this sandbox |
| Android build | `./gradlew :app:assembleDebug` | not run — same reason |

Tests use an isolated temporary SQLite database and never touch a real provider, Gemini or
Razorpay. `conftest.py` builds the app with `ENV=test` and a fixed owner phone
(`+919999900000`) so screening decisions are deterministic.

## Backend suite

- `test_auth.py` — register/login/refresh rotation, refresh reuse rejection, logout, Firebase
  endpoint returns 503 when unconfigured, phone OTP dev branch only in test/development.
- `test_screening.py` — every rule mode, VIP/blocked precedence, schedule windows, forwarding
  never reported as active without configuration, decision cache.
- `test_calls.py` — history pagination, masked numbers in lists, transcript append, summary
  provenance, take-over states, delete cascades, analytics totals.
- `test_billing_privacy.py` — manual billing has no fabricated charges, Razorpay webhook signature
  enforcement, export payload completeness, account deletion removing dependent rows, transcript
  access requiring a purpose and being audited.

## Gateway suite

- codec: μ-law/A-law and resampling round-trips, frame sizing.
- session state: AI audio is dropped after pause/take-over (`accepts_ai_audio` guard), barge-in
  clears the output buffer.
- runner: Gemini setup timeout closes the socket and finalises the call; provider frame ordering;
  backend transcript POSTs are retried but not duplicated.
- providers: Exotel payload path (`("media", "payload")`) parsing, malformed frame rejection.

## Manual verification for a real deployment

1. Forward your number to the RobinX cloud number (conditional forwarding).
2. From another phone, call yourself: the assistant should introduce itself as an AI, answer in
   Hindi and English within one call, and never read back an OTP you pretend to give.
3. Check `/admin`: call appears with transcript, summary labelled `gemini`, masked number.
4. Open a transcript in the admin dashboard: a purpose is required and an audit row appears.
5. Ask the assistant for something outside knowledge: it should offer a callback, not invent facts.
6. Take-over: request it mid-call; the state must stay `requested` unless the provider confirms.

## CI

`backend.yml` runs ruff + pytest + a migration check against Postgres. `voice-gateway.yml` runs
pytest and an import check. `android.yml` runs unit tests, `assembleDebug` and `lintDebug` on a
runner that has the SDK. `deploy.yml` is manual and uses Workload Identity Federation.
