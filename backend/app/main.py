"""FastAPI application entry point.

Called by: uvicorn (app.main:app) and the Dockerfile CMD; tests through TestClient.
Calls: app.config, app.db, every router in app.api, app.agents (tool registry, seeds), app.ml.warmup,
    app.services.scheduler.
"""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.agents import fake_llm
from app.agents.runtime import fail_interrupted_runs, sweep_interrupted
from app.agents.schema import upgrade_agent_tables
from app.agents.seed import ensure_agent_configs
from app.api import (
    account,
    auth,
    checklists,
    datasets,
    faculty,
    ops,
    plan,
    projects,
    proposals,
    public,
    scope,
    submissions,
    trained_models,
)
from app.api.agents_routes import router as agents_router
from app.api.insights import router as ml_router
from app.config import Settings, get_settings, production_problems
from app.db import engine, init_db, startup_lock
from app.edge import EdgeMiddleware
from app.logging_setup import configure_logging
from app.ml.schema import upgrade_ml_tables
from app.ml.warmup import start_warmup
from app.models import User
from app.seeds.demo import DEMO_USERS
from app.seeds.loader import seed_checklists, seed_demo
from app.services import spend_ledger, user_keys
from app.services.rate_limit import limit_agent_runs_by_ip
from app.services.scheduler import shutdown_scheduler, start_scheduler

settings = get_settings()
log = logging.getLogger(__name__)


def bootstrap_database(current: Settings) -> None:
    """Create/upgrade the schema and the seed rows, one instance at a time (see startup_lock)."""
    with startup_lock():
        init_db()
        upgrade_agent_tables(engine)
        upgrade_ml_tables(engine)
        spend_ledger.backfill_from_runs(engine)  # once, when the spend ledger is new; under the ledger lock
        with Session(engine) as session:
            # Runs older than the grace cannot still be streaming anywhere (see fail_interrupted_runs).
            fail_interrupted_runs(session, grace_s=current.interrupted_run_grace_s)
            seed_checklists(session)  # idempotent; keeps checklists edited in the Admin page
            if get_settings().seed_demo:
                if get_settings().is_production:
                    # The demo accounts have a public password; never create them on a production database.
                    log.warning("SEED_DEMO is ignored when ENVIRONMENT=production")
                else:
                    seed_demo(session)  # only when the database has no users yet
            ensure_agent_configs(session)


SWEEP_INTERVAL_S = 300


async def sweep_interrupted_forever(grace_s: int) -> None:
    """Every few minutes, close runs a crashed instance left running (see sweep_interrupted)."""
    while True:
        await asyncio.sleep(SWEEP_INTERVAL_S)
        try:
            await asyncio.to_thread(sweep_interrupted, grace_s)
        except Exception:  # a database hiccup must not end the loop
            log.exception("Sweeping interrupted runs failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    current = get_settings()
    problems = production_problems(current)
    if problems:  # fail the deploy (the new revision never starts) instead of serving with unsafe settings
        raise RuntimeError("Refusing to start: " + "; ".join(problems))
    configure_logging(json_lines=current.is_production if current.log_json is None else current.log_json)
    bootstrap_database(current)
    fake_llm.install_from_env(get_settings().is_production)  # LLM_FAKE=1: scripted model, test/demo only
    start_scheduler(settings)
    # With a grace of 0 the start-up sweep already closed everything; with a grace, orphans younger than it
    # (a crash and restart) are closed once they age past it.
    sweeper = (
        asyncio.create_task(sweep_interrupted_forever(current.interrupted_run_grace_s))
        if current.interrupted_run_grace_s > 0
        else None
    )
    if current.ml_warmup:
        start_warmup()  # the model loads in the background; requests fall back until it is ready
    yield
    if sweeper is not None:
        sweeper.cancel()
    shutdown_scheduler()


def ping_database() -> None:
    with Session(engine) as session:
        session.exec(text("SELECT 1"))


_demo_cache: tuple[float, bool] | None = None  # (when it was checked, the answer)


def clear_demo_cache() -> None:
    global _demo_cache
    _demo_cache = None


def demo_available() -> bool:
    """One-click demo sign-in is offered only outside production, with SEED_DEMO on, while every seeded demo
    account exists (a database that already had users is never seeded). Passwords are not checked here: bcrypt
    on a public, unauthenticated endpoint would be a cheap way to load the server.

    The answer is kept for health_demo_cache_s (30 s) so every keep-warm ping does not query the database; a
    demo account deleted in that time still shows the button until the cache runs out (sign-in then fails).
    """
    global _demo_cache
    s = get_settings()
    if not s.seed_demo or s.is_production:
        return False
    now = time.monotonic()
    if _demo_cache is not None and now - _demo_cache[0] < s.health_demo_cache_s:
        return _demo_cache[1]
    available = _demo_accounts_exist()
    if available is None:  # a database hiccup: answer no, and ask again on the next ping
        return False
    _demo_cache = (now, available)
    return available


def _demo_accounts_exist() -> bool | None:
    """True or False, or None when the database could not be asked."""
    emails = [email for email, _, _ in DEMO_USERS]
    try:
        with Session(engine) as session:
            found = session.exec(select(User.id).where(col(User.email).in_(emails))).all()
    except Exception:  # liveness must not fail on a database hiccup; the flag only hides the demo button
        log.warning("Could not check the demo accounts", exc_info=True)
        return None
    return len(found) == len(emails)


def create_app() -> FastAPI:
    current = get_settings()
    docs = (
        not current.is_production
    )  # no /docs, /redoc or /openapi.json in production: less to map for an attacker
    app = FastAPI(
        title="ProjectPilot API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    # Middleware runs outermost-last-added: EdgeMiddleware sees every request first (origin lock, request id).
    if current.cors_origin_list:  # production is same-origin through the Worker, so CORS_ORIGINS can be empty
        app.add_middleware(
            CORSMiddleware,
            allow_origins=current.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["Retry-After", "X-Review-Id"],  # readable by the browser on cross-origin calls
        )
    app.add_middleware(
        GZipMiddleware, minimum_size=500
    )  # JSON shrinks ~5-10x; text/event-stream is never gzipped
    app.add_middleware(EdgeMiddleware)

    # Agent runs spend the Claude API key: also limited per client IP across all accounts.
    app.include_router(agents_router, dependencies=[Depends(limit_agent_runs_by_ip)])
    # Lane A REST routers (every router carries its own /api prefix).
    for _router in (
        auth.router,
        account.router,
        checklists.router,
        projects.router,
        scope.router,
        datasets.router,
        plan.router,
        proposals.router,
        submissions.router,
        faculty.router,
        ops.router,
        public.router,
        trained_models.router,
        ml_router,
    ):
        app.include_router(_router)

    @app.get("/api/health")
    def health(request: Request) -> dict:
        """Liveness: no model, and no database in production (the demo flag is off there before any
        query), so keep-warm pings never wake Neon; elsewhere the demo flag is cached (demo_available).
        Exempt from the edge gate."""
        return {
            "status": "ok",
            "app": settings.app_name,
            # The deployed commit (Render sets RENDER_GIT_COMMIT); the deploy smoke test compares it.
            "revision": (os.environ.get("RENDER_GIT_COMMIT") or "")[:12] or None,
            "edge": bool(getattr(request.state, "via_edge", False)),
            # Agents run on each user's own key; without one they replay recorded runs (demo mode).
            "byok": user_keys.storage_configured(),
            "llm_fake": fake_llm.fake_enabled() and not get_settings().is_production,
            # The landing and login pages offer one-click demo sign-in only while the demo accounts exist.
            "demo": demo_available(),
        }

    @app.get("/api/ready")
    def ready() -> JSONResponse:
        """Readiness: the database answers (used by the deploy smoke test, not by keep-warm).

        db_ms is how long one SELECT 1 took: the API -> database round trip (plus a pooled connection check).
        """
        started = time.perf_counter()
        try:
            ping_database()
        except Exception:
            log.exception("Readiness check failed")
            return JSONResponse({"status": "unavailable", "db": False}, status_code=503)
        db_ms = round((time.perf_counter() - started) * 1000, 1)
        return JSONResponse({"status": "ready", "db": True, "db_ms": db_ms})

    return app


app = create_app()
