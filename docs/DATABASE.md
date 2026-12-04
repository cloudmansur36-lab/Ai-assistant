# Database

## Engines

- Default: SQLite (`sqlite+aiosqlite:///./robinx.db`) — free, zero-ops, fine for one owner.
- Optional: PostgreSQL (`postgresql+asyncpg://…`) — used in Docker/Cloud SQL. Same schema, same
  migrations; no ORM dialect branches in application code.
- Firebase is **not** required. It is optional and only used for sign-in / push when configured.

## Migrations

Alembic (async env) owns the schema:

```bash
cd backend
alembic revision --autogenerate -m "describe change"
alembic upgrade head
alembic downgrade -1
```

- `AUTO_MIGRATE=true` runs `upgrade head` at startup (convenient for a personal deployment;
  turn it off, or run a migration job, if you prefer explicit releases).
- The first revision is `0001_initial_schema`; generated SQLite DDL is intentionally generic
  (`UTCDateTime` uses `DateTime` with UTC normalisation, JSON columns use `JSON`).

## Tables

| Table | Purpose |
| --- | --- |
| `users` | owner account, email/phone, hashed password, plan, agent name/voice, languages, timezone |
| `refresh_tokens` | rotating refresh tokens (hashed), revocation, user agent, expiry |
| `devices` | registered Android devices, FCM token, app version, screening capability |
| `contacts` | VIP / blocked numbers with display name |
| `call_rules` | rule name, mode, priority, applies-to, schedule (JSON), enabled |
| `calls` | provider ids, direction, status, timings, language, intent, urgency, callback flag, recording key |
| `transcript_lines` | per-call speaker, text, start_ms, language |
| `call_summaries` | summary text, important points, source (`gemini`/`heuristic`), confidence |
| `knowledge_entries` | business facts the AI may use; `approved_for_ai` gate |
| `notifications` | in-app notification records (call, callback, system) |
| `subscriptions` | plan, status, provider, period, provider subscription id |
| `payments` | orders/payments, amount, currency, status, provider ids |
| `usage_events` | per-call minutes and AI usage, for billing and analytics |
| `audit_logs` | who did what: transcript access (with purpose), data deletion, admin changes |
| `alembic_version` | migration state |

All tables carry `user_id` (except `alembic_version`) and index on it; calls additionally index
`provider_call_id` (unique) and `started_at` for history queries.

## Data handling

- **Retention**: `RETENTION_DAYS` (default 180). The purge job deletes calls older than the
  window, cascading transcripts/summaries and removing recordings from the bucket.
- **Deletion**: `POST /api/v1/privacy/delete` removes the user's calls, transcripts, rules,
  contacts, devices, notifications and sessions, then the account; it is audit-logged.
- **Recording**: off by default (`RECORDING_ENABLED=false`) and gated by
  `RECORDING_CONSENT_REQUIRED`. Audio objects are stored under `recordings/{user_id}/{call_id}`
  with a short-lived signed URL; they are never exposed in list responses.
- **Backups**: Cloud SQL automated daily backups + PITR in production; SQLite users should copy
  `robinx.db` (and `-wal`) on a schedule.

## Sizing

One owner, a few hundred calls a month: SQLite is enough. Move to Postgres when you add
concurrent writers (gateway + API + workers), need PITR, or want a managed HA failover.
