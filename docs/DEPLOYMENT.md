# Northstar - Deployment

Northstar runs in production for **$0 a month, with no payment card anywhere**, on three free plans: Cloudflare
Workers (the public site and the web app), Render (the API) and Neon (Postgres). This page explains the design,
the limits with numbers, how a deploy and a rollback work, and the owner's one-time setup in order.

(The product is Northstar. Code identifiers, folders, Docker images and env vars keep the working name
ProjectPilot.)

## 1. The picture

```
 Browser
   |  https://northstar-edge.<account>.workers.dev   (one origin: no CORS)
   v
 Cloudflare Worker "northstar-edge"  (edge/)
   |  - /_next/static/*, public files  -> Workers Static Assets (served before any code runs, free)
   |  - scanner paths (/.env, /wp-admin, *.php) -> 404 here
   |  - adds x-pp-edge-secret, x-pp-client-ip, x-request-id; sets the security headers
   |
   |-- /api/* -------------------------->  Render web service "northstar-api"  (backend/, Docker, Singapore)
   |   (SSE streams pass straight through)     FastAPI + agents + embedding model; refuses anything without
   |                                           the edge secret except GET /api/health
   |                                                 |
   |                                                 v
   |                                          Neon Postgres, project "tessa" = the Northstar database
   |                                          (aws-ap-southeast-1, Singapore; pooled endpoint, sslmode=require)
   |
   |-- everything else --(service binding)-->  Cloudflare Worker "northstar-web"  (frontend/, Next.js via OpenNext)
                                               no public URL; renders each page with a fresh CSP nonce

 Cron Triggers on northstar-edge:  */10 * * * *  GET /api/health (keeps Render awake)
                                   0 9 * * MON   POST /api/cron/checkin (only if WEEKLY_CHECKIN = "on")
```

## 2. Why these hosts

| Part | Host | Why |
|---|---|---|
| Public entry, security headers, routing | Cloudflare Worker `northstar-edge` | Free: 100,000 requests/day; static files are free and unlimited. One origin for pages and `/api`, so production needs no CORS. It holds the edge secret, so the API's public URL is useless without it. |
| Web app (Next.js 15) | Cloudflare Worker `northstar-web` via `@opennextjs/cloudflare` 1.21.1 | OpenNext supports the latest Next 15 minor, and our middleware (edge gate + nonce CSP) runs unchanged. Measured 1.95-2.7 ms CPU per page in workerd, under the free 10 ms limit. 6.9 MiB raw / 1.48 MiB gzip, under the 64 MiB limit. |
| API (FastAPI, Claude agents, ONNX embedding model) | Render free web service `northstar-api` | Runs our Docker image as is, no card needed. 0.1 CPU / 512 MB is enough: measured peak 296 MiB with the embedding model loaded. Google Cloud was dropped (billing verification). Hugging Face Docker Spaces need a paid plan to create. |
| Database | Neon free, Singapore | Real Postgres, scales to zero, free. Render's free Postgres expires after 30 days. |

**Region.** Render's free regions are Oregon, Ohio, Virginia, Frankfurt and Singapore; Neon's nearest is Singapore
(`aws-ap-southeast-1`). Both are in Singapore because every API request makes several database round trips: the
heaviest page, `GET /api/projects/{id}`, runs 11 SQL statements one after another (measured, below), so every
millisecond of distance is paid 11 times. Across an ocean that is easily over a second per page; inside one region
it is a few milliseconds. After deploy, `GET /api/ready` reports `db_ms`, the measured time of one query.

## 3. Free-plan limits, and how Northstar stays inside them

| Limit (source) | Value | Northstar |
|---|---|---|
| Workers Free requests ([limits](https://developers.cloudflare.com/workers/platform/limits/)) | 100,000/day, resets 00:00 UTC | One page view: 1 edge request for the HTML plus 1 per API call. Static files are not counted. The keep-warm cron adds 144/day. |
| Workers Free CPU | 10 ms per request ("some built-in flexibility" for rare overruns; consistent overruns end with error 1102) | Measured 1.95-2.7 ms per page render (workerd, 200 requests per page). Waiting on the network does not count, so long SSE streams are fine. |
| Workers size | 64 MiB uncompressed (no compressed limit) | web 6.9 MiB, edge 9.5 KiB |
| Workers Cron Triggers | 5 per account | 2 |
| Render free web service ([free](https://render.com/docs/free)) | 0.1 CPU, 512 MB; sleeps after 15 min without inbound traffic; wakes in about a minute; 750 instance hours per workspace per month | The keep-warm cron calls `/api/health` every 10 minutes (5 minutes of margin), so it never sleeps: a full month is 744 hours, inside the 750. Do not add a second always-on free Render service in the same workspace. |
| Render free features | no pre-deploy command, no shell, disk lost on restart | The schema is created at start-up under a Postgres advisory lock. Uploaded PDFs are not kept (`KEEP_UPLOAD_FILES=false`): only the extracted text, which is in the database. |
| Neon Free compute ([plans](https://neon.com/docs/introduction/plans)) | 100 CU-hours/month per project; scales to zero after 5 idle minutes (fixed on Free) | The keep-warm never touches the database (`/api/health` has no query), so Neon sleeps whenever nobody uses the site and wakes on the next query ("within a few hundred milliseconds", Neon docs). |
| Neon Free storage and transfer | 1 GB storage per project, 5 GB public network transfer per month | A class demo uses a few MB. |
| Claude API | your own credit | The API's spend guards: `MAX_DAILY_COST_USD_PER_PROJECT=2.5`, `MAX_RUNS_PER_HOUR_PER_USER=10`, `AGENT_RUN_RATE_LIMIT_IP=10` per hour, 5 new accounts per IP per hour. `MAX_DAILY_COST_USD_GLOBAL=5.0` (set in `render.yaml`) caps the total model spend of all projects and users per UTC day: every model call reserves its worst-case cost in the spend ledger first and is refused once the cap would be passed, so more accounts or addresses cannot multiply it. The API refuses to start in production with it at 0 or below. Also set a monthly limit in the Anthropic Console (owner step 1) as the backstop. The caps are sized so one full pipeline (about $1.60 real, with worst-case reservations several times higher) can finish. |

**If Neon never shows "Idle".** Neon's docs do not say whether an open but idle connection keeps the compute awake.
The API connects through Neon's pooled endpoint (PgBouncer in transaction mode), so its idle connections hold no
Postgres server connection. A compute that never scales to zero would use about 186 CU-hours a month (0.25 CU x
744 h), above the free 100. After the first day, check the Neon console: with nobody using the site the compute
should show as idle/suspended. If it does not, set `DB_POOL_SIZE=0` on Render (no connection pool: each request
opens and closes its own connection, a few milliseconds more per request).

## 4. Measured numbers

Local measurements on the devbox (raw output under the evidence folder, not in the repo). Render and Cloudflare
will differ somewhat; these are the planning numbers.

**API as a Render free instance** (`docker run --cpus 0.1 --memory 512m`, Postgres beside it, the image with the
embedding model):

| What | Time |
|---|---|
| Start to first `/api/health` 200, empty database (schema + demo seed with ML scoring) | 57.1 s |
| Start to first `/api/health` 200, database ready (a restart or wake-up) | 37.9 s |
| Login (bcrypt at 0.1 CPU) | 2.2 s |
| Ordinary reads (`/api/projects`, `/api/projects/{id}`, insights from stored embeddings) | 90-100 ms |
| Embedding model: load + first encode | 14.0 s |
| Embedding: 1 / 8 / 32 chunks of about 90 words | 0.6 / 4.2 / 15.4 s |
| Peak memory with the model loaded | 296 MiB (limit 512) |

The model loads on first use after each start, and new text (a new submission) is embedded during the request that
needs it; stored embeddings are reused. At 0.1 CPU a 32-chunk report adds about 15 s to its first review. The
keep-warm cron means a start happens only after a deploy.

**API latency on 1 CPU with TLS Postgres** (production mode, through the edge gate; p50 / p95, 60 requests each):
`/api/health` 0.7 / 1.4 ms, `/api/ready` 2.0 / 4.0, `/api/auth/me` 3.4 / 6.5, `/api/projects` 4.8 / 8.2,
`/api/projects/{id}` 8.4 / 11.5, milestones 4.1 / 7.4, submissions 4.5 / 7.0, runs 4.0 / 5.2.

**SQL statements per request:** health 0, ready 1, me 1, projects list 4, project page 11, milestones 3,
submissions 3, runs 3.

**Web Worker:** 1.95-2.7 ms CPU per page (`/`, `/login`, `/dashboard`, `/projects/1`, `/projects/1/plan`); first JS
load 160 kB (`/`) to 379 kB (`/projects/[id]/reviews`), 102 kB of it shared.

## 5. Settings and secrets: where each value lives

Generate each secret on your own machine, one per name (never reuse one value for two names, never commit it):

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

| Name | Secret? | Where it is set | Notes |
|---|---|---|---|
| `DATABASE_URL` | yes | Render | Neon **pooled** connection string; it must contain `sslmode=require` (the API refuses to start otherwise) |
| `JWT_SECRET` | yes | Render | 32+ characters (the API refuses to start otherwise) |
| `EDGE_SECRET` | yes | Render, `northstar-edge`, `northstar-web`, GitHub (smoke test) | the same value in all four; 32+ characters |
| `CRON_SECRET` | yes | Render, `northstar-edge` | the same value in both; only used if the weekly check-in is on |
| `KEY_ENCRYPTION_SECRET` | yes | Render | 32+ random characters; encrypts each user's own API key. Unset: nobody can save a key and every visitor gets demo mode. Changing it makes saved keys unreadable (users save them again) |
| `ANTHROPIC_API_KEY` | no longer used | - | the web app never reads it: runs use each user's own key or replay recordings. Only `python -m app.cli demo-run` uses it, run by the owner, not on Render |
| `FACULTY_INVITE_CODE` | yes | Render | what a lecturer types to register as faculty; the public demo code is refused in production |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | yes | GitHub | for the deploy workflow |
| fixed settings (`ENVIRONMENT=production`, `SEED_DEMO=false`, spend guards, `PORT=8080`, ...) | no | `render.yaml` | change them there (a commit) or in the Render dashboard |
| `PUBLIC_DEMO` | no | `render.yaml` (`true`) | the one-click read-only demo; safe in production (no password, no writes, no model calls). `false` hides the button and turns off `POST /api/demo/session` |
| `API_ORIGIN`, `WEEKLY_CHECKIN` | no | `edge/wrangler.toml` | |
| `DEPLOY_ENABLED`, `PUBLIC_URL`, `API_ORIGIN_URL` | no | GitHub variables | |

The API refuses to start in production with a default or short `JWT_SECRET`, a short `EDGE_SECRET`, `SEED_DEMO`
on, the fake model on, SQLite, or a database URL without `sslmode`; and on Render without `ENVIRONMENT=production`.
A refused start fails the Render deploy, and the previous version keeps serving.

## 6. Owner setup, in order (one time)

1. **Anthropic Console:** set a monthly spend limit for the workspace the API key belongs to (the Console's
   limits settings; for example $5). The site is public; this is the hard ceiling whatever happens in the app.
2. **Generate the secrets** with the command in section 5: `JWT_SECRET`, `EDGE_SECRET`, `CRON_SECRET`, and a
   `FACULTY_INVITE_CODE`. Keep them in your password manager.
3. **Neon** (project `tessa`, Singapore, already created): Connection details > choose the pooled connection >
   copy the connection string. Check that it ends with `sslmode=require` (add `?sslmode=require` if not).
4. **Render** (signed in with GitHub): New > Blueprint > pick this repository and the `main` branch. Render reads
   `render.yaml` and proposes the service `northstar-api` (free, Singapore). Paste the six secret values it asks for
   (`DATABASE_URL`, `JWT_SECRET`, `EDGE_SECRET`, `CRON_SECRET`, `KEY_ENCRYPTION_SECRET`, `FACULTY_INVITE_CODE`) and apply.
   When the deploy is live, check:
   - `https://northstar-api-62wr.onrender.com/api/health` answers `{"status":"ok",...,"edge":false}`
   - `https://northstar-api-62wr.onrender.com/api/projects` answers 403 (the edge gate works)
5. **Cloudflare** (free account): Workers & Pages: note your `workers.dev` subdomain. Then My Profile > API Tokens >
   Create Token > template **Edit Cloudflare Workers**, scoped to your account only (no zones needed for
   workers.dev) > create, and copy the token. Copy your Account ID (Cloudflare docs: "Find account and zone IDs").
6. **GitHub** (repository Settings > Secrets and variables > Actions):
   - Secrets: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `EDGE_SECRET`
   - Variables: `PUBLIC_URL` = `https://northstar-edge.<subdomain>.workers.dev`,
     `API_ORIGIN_URL` = `https://northstar-api-62wr.onrender.com`, `DEPLOY_ENABLED` = `true`
7. **First Worker deploy:** Actions > Deploy > Run workflow. It deploys `northstar-web`, then `northstar-edge`.
   This first smoke test fails with "Edge is not configured" because the Workers have no secrets yet, and the
   rollback step after it fails too (there is no earlier version to go back to); both are expected.
8. **Worker secrets** (Cloudflare dashboard > Workers & Pages > the Worker > Settings > Variables and Secrets >
   Add, type Secret): on `northstar-edge` add `EDGE_SECRET` and `CRON_SECRET`; on `northstar-web` add
   `EDGE_SECRET`. Secrets stay across later deploys.
9. **Run the Deploy workflow again.** It must end green, and its "Smoke test (API, warning only)" step must be
   green too: the first checks pages, security headers and the nonce CSP; the second the edge secret, the
   database (`db_ms`) and the origin lock on the Render URL.
10. **First admin account** (self-registration can never create one). On your machine, with Docker and the
    repository checked out:
    ```sh
    docker build -f backend/Dockerfile -t northstar-api .
    docker run -it --rm -e DATABASE_URL='<the Neon pooled URL>' northstar-api \
      python -m app.cli create-user --email you@example.edu --name "Your Name" --role admin
    ```
    It asks for the password (12+ characters) and never takes it on the command line.
11. **Optional:** the weekly autonomous check-in calls Claude for every project. To turn it on, set
    `WEEKLY_CHECKIN = "on"` in `edge/wrangler.toml` (a commit; the next deploy applies it).

## 7. Deploys and rollbacks

- **A push to `main`** runs CI. When the checks pass, Render builds and deploys the API by itself
  (`autoDeployTrigger: checksPass`, only when `backend/` changed). The Deploy workflow builds the web app with
  OpenNext, deploys `northstar-web` then `northstar-edge`, and runs `deploy/smoke.sh` against the live site:
  the Workers' checks decide the result, the API's checks only warn (they test the API Render still serves, the
  previous commit, and a failing check would stop Render from deploying the commit that fixes it).
- The Deploy workflow never waits for Render (Render waits for the workflow's checks, so waiting would deadlock).
  After Render shows the new deploy as live, run **Actions > Smoke** with the commit: it checks that
  `/api/health` reports that commit (`revision`).
- **Zero downtime:** Render deploys without downtime and uses the health check path (`/api/health`) to decide the
  new API is up. A start that fails (for example the production guards refusing a setting) fails the deploy. While two API
  copies overlap, a new copy never marks the old copy's running agent runs as failed (`INTERRUPTED_RUN_GRACE_S`).
- **Rollback, Workers:** automatic when the Workers' smoke test fails (`wrangler rollback` of each Worker this
  run deployed, to the version before it). By hand:
  `npx wrangler rollback --name northstar-edge` (and `northstar-web`), or the dashboard's Deployments tab.
- **Rollback, API:** revert the commit on `main` (Render redeploys the previous code), or roll back to an earlier
  deploy from the service's deploy history in the Render dashboard.
- **Rotating a secret:** set the new value in every place listed in section 5 at once (Render first, then the
  Workers, then GitHub). Changing `JWT_SECRET` signs everyone out.

## 8. Sleeping, waking and the keep-warm

- The free Render service sleeps after 15 minutes without inbound traffic. The edge Worker's cron calls
  `/api/health` every 10 minutes (`*/10`), so in normal operation it never sleeps. (It was `*/14`: 14-minute gaps left
  only 1 minute of margin for a late or failed ping.)
- If it does sleep (for example right after Render restarts it), the first request takes about a minute. The edge
  turns Render's interim error into `503 {"code":"waking_up"}` with `Retry-After: 5`. The web app shows a "waking
  up" banner, retries reads by itself for up to 90 s, and never repeats a write.
- Neon sleeps on its own after 5 idle minutes and wakes on the next query.

## 9. Moving to a custom domain later

1. Add the domain to Cloudflare (free plan), with its nameservers at your registrar.
2. In `edge/wrangler.toml` uncomment `routes`, set the hostname and zone, and set `workers_dev = false`.
3. In the dashboard set the route's failure mode to **Fail closed**.
4. Update the GitHub variable `PUBLIC_URL`, then deploy.
5. Then the zone's free WAF settings apply (docs/SECURITY.md, "Cloudflare settings"); they do not apply to
   `workers.dev`.

**Trained models in the API image.** `render.yaml` builds `backend/Dockerfile` with the repository root as the
Docker context, so the image copies the trained models (`training/artifacts/*/`: `head.json`, `model.safetensors`,
`summary.json` and the word-part files listed in the root `.dockerignore`, about 52.6 MB) to `/opt/trained` (`TRAINED_MODELS_DIR`). The root `.dockerignore` keeps everything
else (frontend, edge, training data and notebooks) out of the context. No download or extra secret is needed.

## 10. Local stack (as production)

```sh
docker build -f backend/Dockerfile -t projectpilot-api .   # the production API image (context: repo root)
cd frontend && npm ci && npm run cf:build         # the web Worker (OpenNext)
cd ../edge && npm ci && bash scripts/collect-assets.sh ../frontend
```

`npx wrangler dev` runs each Worker locally (secrets in a git-ignored `.dev.vars`). Without a `WEB` binding the edge
uses `WEB_ORIGIN`, for example a local `next start`.
