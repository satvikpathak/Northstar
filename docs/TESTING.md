# Northstar - Testing

## Backend unit and API tests

The backend runs in Docker (image `projectpilot-api:dev`, built from `backend/Dockerfile` with `DEV=1`):

```sh
docker run --rm --user $(id -u):$(id -g) -e HOME=/tmp -e RUFF_CACHE_DIR=/tmp/rc -e PYTHONDONTWRITEBYTECODE=1 \
  -v $PWD/backend:/app projectpilot-api:dev \
  sh -c "ruff check . && ruff format --check . && pytest -q -p no:cacheprovider"
```

Tests use an in-memory SQLite database and never call Claude: agent tests script the model with
`FakeAnthropic` (`backend/app/agents/fake_llm.py`, re-exported by `backend/tests/agents/fakes.py`).

## Frontend checks

```sh
cd frontend
npm ci
npm run lint
npm run typecheck
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run build
```

`NEXT_PUBLIC_MOCK=1` builds the UI against in-browser fixtures (`src/lib/mock/`) instead of the API.

## End-to-end tests (Playwright)

`frontend/e2e/happy-path.spec.ts` drives the real web app against the real API: register, create a project,
mentor chat delegating to the Scope Refiner, accept the scope, plan milestones and accept (Gantt), download
the `.ics`, submit a text update and open the review report, then the Activity page. It runs at 1366 px
(`desktop`) and 390 px (`mobile`) and fails on any console error or failed request.
`frontend/e2e/account-settings.spec.ts` covers the Settings page: download my data, delete a project (typed
name), the wrong-password error, then delete the account, sign-out and the refused sign-in afterwards.

There is no Anthropic API key in tests. Start the API with `LLM_FAKE=1`: a scripted model
(`DemoScriptClient` in `backend/app/agents/fake_llm.py`) that calls the real tools, so delegation,
proposals and reviews go through the normal code paths. It is ignored when `ENVIRONMENT=production`, and
`GET /api/health` reports `"llm_fake": true` while it is on.

1. API with the fake model (fresh SQLite database, demo accounts seeded):

   ```sh
   docker run -d --name pp-e2e-api -p 8000:8000 \
     -e DATABASE_URL=sqlite:////tmp/pp.db -e UPLOAD_DIR=/tmp/uploads -e SEED_DEMO=true \
     -e LLM_FAKE=1 -e SCHEDULER_ENABLED=false -e CORS_ORIGINS=http://localhost:3000 \
     -e AGENT_RUN_RATE_LIMIT_IP=0 -e REGISTER_RATE_LIMIT_IP=0 -e REGISTER_RATE_LIMIT_IP_DAY=0 \
     -v $PWD/backend:/app projectpilot-api:dev uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

2. Web app built against it:

   ```sh
   cd frontend
   NEXT_PUBLIC_API_URL=http://localhost:8000 npm run build
   PORT=3000 npm start
   ```

3. Tests (first time: `npx playwright install chromium`):

   ```sh
   cd frontend
   E2E_BASE_URL=http://localhost:3000 npm run test:e2e
   ```

Each run registers new accounts, so it can be repeated against the same database. The command in step 1
turns off (0) three per-client-IP limits that repeated local runs from one address would hit:
`REGISTER_RATE_LIMIT_IP` (5 new accounts per hour), `REGISTER_RATE_LIMIT_IP_DAY` (20 per day) and
`AGENT_RUN_RATE_LIMIT_IP` (20 agent runs per hour across all accounts; without it an overnight run got a 429
part-way). Production keeps its limits. Agent runs also count
towards `MAX_RUNS_PER_HOUR_PER_USER` and `MAX_DAILY_COST_USD_PER_PROJECT` (the fake model reports token
usage like the real one); a 429 means a cap was hit. Failure screenshots and traces go to
`frontend/test-results/` (`npx playwright show-trace <trace.zip>`).

Without `LLM_FAKE`, a user who saved no API key gets demo mode: every agent action replays a recorded real run
(`backend/app/demo/recordings.json`), labelled "Recorded run", and nothing is written to the project.
`ANTHROPIC_API_KEY` is never used by the web app.
