# Deployment

## Local

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt -r voice-gateway/requirements.txt
cd backend && cp .env.example .env && alembic upgrade head && uvicorn app.main:app --port 8000
```

SQLite is the default (`AUTO_MIGRATE=true` creates/upgrades on boot). Build the dashboard with
`cd admin-web && npm install && npm run build`; the backend serves it at `/admin`.

Docker stack (Postgres + Redis + API + gateway):

```bash
docker compose -f infrastructure/docker/docker-compose.yml up --build
```

## Google Cloud (Terraform)

```bash
cd infrastructure/terraform
cat > terraform.tfvars <<'T'
project_id   = "your-project"
environment  = "staging"
image_tag    = "latest"
github_repo  = "you/robynx"
T
terraform init && terraform apply
```

Terraform creates: VPC + connector, Cloud SQL Postgres 16 (private IP, backups, PITR in prod),
Memorystore Redis, GCS recordings bucket with lifecycle, Pub/Sub topic + subscription,
Cloud Tasks queue, Secret Manager secrets, two Cloud Run services, IAM bindings and alert
policies. It does **not** create third-party accounts.

After apply:

```bash
# Fill the values that require your accounts
printf '%s' 'postgresql+asyncpg://robinx:PASSWORD@/robinx?host=/cloudsql/CONNECTION' | \
  gcloud secrets versions add robinx-staging-database_url --data-file=-
gcloud secrets versions add robinx-staging-gemini_api_key --data-file=gemini.key
terraform output media_stream_public_url
```

Then run `.github/workflows/deploy.yml` (needs `GCP_WORKLOAD_IDENTITY_PROVIDER`,
`GCP_DEPLOY_SERVICE_ACCOUNT`, `GCP_PROJECT_ID`, `GCP_REGION`). No long-lived keys are stored.

## Gateway specifics

The voice gateway is not a normal request/response service:

- `min_instance_count = 1`, `cpu_idle = false`, `timeout = 3600s`, session affinity on.
- Exposed publicly because telephony providers connect from their networks; call tokens are
  single-use and bound to `call_id` + provider session.
- Cloud Run closes idle connections; the gateway sends WebSocket pings every 20 s.

## Environment variables

See `backend/.env.example`. In production set at least: `ENV=production`, `SECRET_KEY`,
`DATABASE_URL`, `API_BASE_URL`, `MEDIA_STREAM_PUBLIC_URL`, `INTERNAL_SERVICE_TOKEN`,
`TELEPHONY_PROVIDER` + provider credentials, `GEMINI_API_KEY`, `GEMINI_LIVE_MODEL`, `SINGLE_OWNER`.

## Database migrations in production

Either keep `AUTO_MIGRATE=true` (simplest for one owner) or set it to `false` and run:

```bash
gcloud run jobs create robinx-migrate --image <api-image> --command alembic --args upgrade,head
```

Tests in CI already apply the migration chain to a fresh Postgres instance, so a broken revision
fails before deploy.

## Android release

1. Create an upload keystore (`keytool -genkeypair -v -keystore upload.jks -alias robinx ...`).
2. Export `ROBINX_KEYSTORE_PATH`, `ROBINX_KEYSTORE_PASSWORD`, `ROBINX_KEY_ALIAS`,
   `ROBINX_KEY_PASSWORD`. The release build type only enables signing when they are all present.
3. `./gradlew :app:bundleRelease` → `app/build/outputs/bundle/release/app-release.aab`.
4. Upload to Play Console (internal testing → closed → production).

The Gradle wrapper jar is not committed in this workspace (generated binary); run
`gradle wrapper --gradle-version 8.7` once locally or let CI's `gradle/actions/setup-gradle`
handle it.

## Post-deploy checklist

- `GET /api/v1/health/ready` → 200.
- `GET /api/v1/ai/status` → `gemini: true`, expected telephony provider.
- `/admin` loads and shows a real call after the first forwarded call.
- Alerts received on the configured channel when a 5xx spike is simulated.
- Secrets rotated once after the first successful deploy.
