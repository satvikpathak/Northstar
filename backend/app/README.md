# backend/app - the FastAPI package

## Map

- `main.py` - `create_app()`: middleware, routers, `/api/health`, `/api/ready`; `lifespan` runs `bootstrap_database`, the scheduler and the ML warm-up.
- `config.py` - `Settings`: every tunable, each overridable by its upper-case env var (`AGENT_MAX_TOKENS=4000`). `production_problems` refuses unsafe production start-ups.
- `edge.py` - `EdgeMiddleware`: origin lock (`x-pp-edge-secret`), client IP (`x-pp-client-ip`), request id, access log.
- `auth.py` - bcrypt passwords, JWT tokens, `get_current_user`, `require_role`, `get_project_for_user`.
- `db.py` - SQLAlchemy engine, `init_db`, `startup_lock`, `get_session`.
- `models.py` - SQLModel tables (User, Project, Milestone, Submission, Review, AgentConfig, AgentRun, ...). `schemas.py` - request and response models.
- `logging_setup.py` - JSON log lines in production, each with the request id. `cli.py` - `python -m app.cli create-user ...` and `python -m app.cli demo-run --max-usd 2.00`.
- `build_stats.json` - test count shown on the landing page (written by `backend/scripts/gen_build_stats.py`).
- `api/` - REST and SSE routers (see `api/README.md`).
- `agents/` - Claude agents: runtime loop, client, pricing, seeds, tools (see `agents/README.md`).
- `ml/` - local ML layer: embeddings, BM25, reranker, novelty, evidence, priors (see `ml/README.md`).
- `trained_models/` - numpy inference for our two trained MLP heads (see `trained_models/README.md`).
- `services/` - business logic shared by routers and agents (see `services/README.md`).
- `seeds/` - checklist YAML files (`seeds/checklists/`) and demo data (`demo.py`, `loader.py`).

## Request path

1. Cloudflare Worker (`edge/src/proxy.ts`) forwards `/api/*` to the API and adds `x-pp-edge-secret`, `x-pp-client-ip` and `x-request-id`.
2. `EdgeMiddleware` (`edge.py`) runs first. With `EDGE_SECRET` set it answers 403 to any request without the secret, except exactly `GET /api/health`.
3. `GZipMiddleware`, then `CORSMiddleware` (only when `CORS_ORIGINS` is set).
4. Router in `api/`. Auth comes from dependencies in `api/deps.py` (`CurrentUser`, `StaffUser`, `AdminUser`, `ProjectDep`). The agents router also has `limit_agent_runs_by_ip`.
5. The route calls a service (`services/`), the ML layer (`ml/`) or an agent (`agents/runtime.py`, `AgentRuntime.run`, streamed as SSE).
6. Data is read and written through a `Session` from `db.get_session`.

Change a limit or threshold in `config.py` (restart the API). A new router must be listed in `create_app()` in `main.py`.
