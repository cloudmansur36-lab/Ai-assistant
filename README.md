# ROBINX AI

An AI receptionist for your own phone number: it screens scam calls on the device, answers
business calls with a bilingual Gemini Live voice agent, records the outcome, and reports
everything in an Android app and an admin dashboard.

Personal / single-owner deployment by design: `SINGLE_OWNER=true` makes every account an owner,
and nothing is shared between tenants because there is only one.

## What actually happens on a call

1. An unknown caller reaches your Android number.
2. The CallScreeningService asks the server what to do and lets the call ring, rejects it, or
   rejects it **to forward** to your RobinX cloud number (only when you have configured
   conditional forwarding with your carrier and marked it enabled in the app).
3. On the cloud number, the telephony provider streams audio to the voice gateway, which talks
   to Gemini Live in real time. The assistant introduces itself as an AI on every call.
4. The backend stores a transcript, a summary (labelled `gemini` or `heuristic`), intent, urgency
   and callback flag. The app and dashboard show them.

Android cannot answer calls or access cellular audio — no app can without system privileges.
That is why AI answering is forwarding-based, and why the app never claims otherwise.

## Repository layout

```
android/            Kotlin + Compose app, 9 Gradle modules
backend/            FastAPI service, SQLAlchemy async, Alembic, JWT + Firebase auth
voice-gateway/      WebSocket media gateway: telephony audio <-> Gemini Live
admin-web/          Vite + React + TS dashboard, served by the backend at /admin
infrastructure/     Terraform (Cloud Run, Cloud SQL, Memorystore, GCS, Pub/Sub) + Docker
docs/               Architecture, telephony, Gemini, database, API, security, deployment, testing
.github/workflows/  backend / gateway / android CI, manual deploy
```

## Quick start (local, free)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt -r voice-gateway/requirements.txt

cd backend
cp .env.example .env            # SQLite by default, no Gemini key required
alembic upgrade head
uvicorn app.main:app --port 8000
```

Open <http://localhost:8000/api/v1/health> and <http://localhost:8000/admin>.

Admin UI build:

```bash
cd admin-web && npm install && npm run build   # outputs dist/ that the backend serves
```

Voice gateway:

```bash
cd voice-gateway && uvicorn app.main:app --port 8081
```

Full stack in Docker (Postgres + Redis + API + gateway):

```bash
docker compose -f infrastructure/docker/docker-compose.yml up --build
```

Android (needs JDK 17 + Android SDK — not buildable in this sandbox):

```bash
cd android
gradle wrapper --gradle-version 8.7     # once, creates the wrapper jar
./gradlew :app:testDebugUnitTest :app:assembleDebug
```

## Simulation vs. live

| Area | Without accounts | With your accounts |
| --- | --- | --- |
| AI text (summaries, intents, knowledge) | Labelled heuristic fallback | Freebuff API (`FREEBUFF_API_KEY`) |
| Live voice answering | Not available; app says so | Needs a realtime audio key (Gemini Live) |
| Telephony | `sandbox` provider: no PSTN audio | Exotel / Knowlarity / SIP |
| Payments | `manual` mode, no charges | Razorpay orders + webhooks |
| Push | Disabled | Firebase Cloud Messaging |
| SMS OTP | Dev code only in development/test | Provider integration still required |

Nothing is faked: when a dependency is missing, the API reports the capability as disabled and
the app displays that state instead of a success message.

## Owner actions before real calls

1. **Telecom**: get a virtual number and outbound/inbound media streaming from Exotel (or
   Knowlarity / SIP trunk). Indian telecom rules require KYC and DLT-registered headers for
   commercial calling; carrier call forwarding is a customer setting.
2. **Gemini**: create an API key in Google AI Studio with Live API access; store it in Secret
   Manager as `GEMINI_API_KEY`. Never in the app or in git.
4. **Android signing**: create an upload keystore, then set `ROBINX_KEYSTORE_PATH`,
   `ROBINX_KEYSTORE_PASSWORD`, `ROBINX_KEY_ALIAS`, `ROBINX_KEY_PASSWORD`.
5. **Play Console** registration and the data-safety declarations listed in
   `docs/PLAY_STORE_CHECKLIST.md`.
6. **Deployment**: `terraform apply` in `infrastructure/terraform`, fill the secrets, then run
   the deploy workflow (Workload Identity Federation, no long-lived keys).

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Telephony](docs/TELEPHONY.md)
- [Freebuff AI provider](docs/FREEBUFF.md)
- [Gemini Live (voice)](docs/GEMINI.md)
- [Database](docs/DATABASE.md)
- [API](docs/API.md)
- [Security & privacy](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Testing](docs/TESTING.md)
- [Play Store checklist](docs/PLAY_STORE_CHECKLIST.md)

## License

Proprietary, single-owner use.
# Ai-assistant
