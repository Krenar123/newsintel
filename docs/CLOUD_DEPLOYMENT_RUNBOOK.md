# NewsIntel Cloud Deployment Runbook

This is the practical path from local dev to a first public/pilot deployment.

## Target Architecture

- Frontend: Vite build served by Nginx at `https://app.yourdomain.com`.
- API: FastAPI/Uvicorn at `https://api.yourdomain.com`.
- Database: managed PostgreSQL preferred; Docker Postgres acceptable for a first small VPS pilot.
- Scheduler: one long-running worker using `scripts/scheduler.py` every 15 minutes.
- Storage: persistent volume or object storage for PDFs, reports, and backups.
- Backups: daily provider snapshots plus manual backup before historical ingestion.

## First Deployment

1. Create production secrets from `.env.production.example`.
2. Set exact public URLs:
   - `PUBLIC_FRONTEND_URL`
   - `PUBLIC_API_URL`
   - `CORS_ORIGINS`
   - `VITE_API_BASE_URL`
3. Use strong values for:
   - `POSTGRES_PASSWORD`
   - `SEED_ADMIN_PASSWORD`
   - SMTP credentials, if email is enabled
   - `AI_API_KEY`, if production AI is enabled
4. Keep these safety switches explicit:
   - `AI_GROUNDING_REQUIRED=true`
   - `SMTP_ENABLED=false` until delivery is tested
5. Start the production stack:

```powershell
docker compose --env-file .env.production -f docker-compose.production.yml up --build -d
```

6. Validate the environment:

```powershell
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/validate_env.py --strict --check-db
```

7. Run smoke test from your local machine against the public API:

```powershell
.\venv\Scripts\python.exe scripts\smoke_test.py --base-url https://api.yourdomain.com --email admin@yourdomain.com --password YOUR_ADMIN_PASSWORD
```

8. Rebuild the search index if this deployment carried existing data --
   a restored backup, a SQLite-to-Postgres migration, or any release that
   changed search normalization:

```powershell
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/backfill_search_text.py --force
```

   Rows written by an older normalizer look indexed and simply stop
   matching, so nothing fails loudly. Admin > Search Index reports them
   as stale with examples; the gap counters beside it stay at zero,
   because the text is present, just wrong.

## Before Enabling Paying Users

- Admin login works through the public frontend.
- API smoke test passes.
- Scheduler heartbeat is fresh in Admin.
- Source config validation has no critical issues.
- Search quality is `ready`, with no rows reported as indexed by an older
  normalizer. If it says `needs backfill`, run step 8 above and re-check.
- Legal readiness is visible and still marks research-lead areas clearly.
- Client users only see their own client workspace.
- A database backup exists and a restore plan has been reviewed.
- SMTP is tested before enabling digest email.
- Every personalized dashboard passes the three-second benchmark.
- Invalid logins are throttled and cross-client dashboard access returns 403.

## Historical Data Rollout

Do not run a huge archive fetch first.

1. Plan the current gap:

```powershell
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/plan_historical_ingestion.py --country mk --date-from 2010-01-01 --target-per-source 1000
```

2. Add archive configs source by source.
3. Backfill the last 2-3 years for 3-5 reliable sources.
4. Build political figure and party dossiers from those years.
5. Expand older years only after duplicate rate and article quality are acceptable.
6. Check Admin > Search Index after each batch. Archive imports that
   bypass normal ingestion write their own search text, and a batch that
   lands with stale blobs is invisible until someone searches for a word
   it holds.

## Backup

Before deployments, source-config changes, or historical ingestion:

```powershell
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/backup_database.py --label before-change
```

Preview restore steps:

```powershell
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/restore_database.py data/backups/YOUR_BACKUP_FILE
```

Only execute restore after stopping API/scheduler and creating a fresh backup.

## Rollback

1. Stop scheduler first to prevent new writes:

```powershell
docker compose --env-file .env.production -f docker-compose.production.yml stop scheduler
```

2. Keep API available if the issue is only ingestion/reporting.
3. If database restore is needed, stop API too and follow the restore plan.
4. Restart in order: `db`, `api`, `frontend`, `scheduler`.
5. Run smoke test again.

## Request Logs

The API logs one structured line per request: method, matched route
template, status, duration, request id, and the *names* of the query
parameters. It never logs a query value, a request body, a token or an
email address.

Uvicorn's own access log is disabled in production and in the image
default, because its line carries the raw query string -- a search
would write a named individual and an allegation into the container
log, which ships and is retained outside everything else this product
does about permissions. Keep it off. If a request needs tracing, the
`x-request-id` header is echoed back and appears on every log line for
that request.

## Health Endpoints

- `GET /health` is liveness. It answers while the database is down, on
  purpose: restarting the API does not repair a database.
- `GET /health/ready` is readiness. It checks the database is reachable
  and the core tables exist, and returns 503 when not. The API
  container's healthcheck and the frontend's `depends_on` both use it.
- Neither needs a token; readiness reports only whether the process can
  serve, never why not, because the reason can carry the connection
  string. The reason goes to the API log.

## Ongoing Operations

- Check Admin Fix Queue daily.
- Check Source Health after ingestion changes.
- Keep scheduler interval at 15 minutes unless sources start rate-limiting.
- Review legal references before enabling legal-heavy response features for a real client.
- Keep Facebook/social integrations parked until news ingestion is stable in production.
