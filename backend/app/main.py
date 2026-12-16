"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session, col, select

from app.agents import fake_llm, llm
from app.agents.runtime import fail_interrupted_runs
from app.agents.schema import upgrade_agent_tables
from app.agents.seed import ensure_agent_configs
from app.api import auth, checklists, datasets, faculty, plan, projects, proposals, public, scope, submissions
from app.api.agents_routes import router as agents_router
from app.config import get_settings
from app.db import engine, init_db
from app.models import User
from app.seeds.demo import DEMO_USERS
from app.seeds.demo_runs import seed_demo_runs
from app.seeds.loader import seed_checklists, seed_demo
from app.services.scheduler import shutdown_scheduler, start_scheduler

settings = get_settings()
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    upgrade_agent_tables(engine)
    with Session(engine) as session:
        fail_interrupted_runs(session)  # nothing survives a restart, so "running" rows are stale
        seed_checklists(session)  # idempotent; keeps checklists edited in the Admin page
        if get_settings().seed_demo:
            if get_settings().is_production:
                # The demo accounts have a public password; never create them on a production database.
                log.warning("SEED_DEMO is ignored when ENVIRONMENT=production")
            else:
                seed_demo(session)  # only when the database has no users yet
        ensure_agent_configs(session)
    fake_llm.install_from_env(get_settings().is_production)  # LLM_FAKE=1: scripted model, test/demo only
    if get_settings().seed_demo and not get_settings().is_production:
        try:
            runs = await seed_demo_runs()  # scripted model only; a no-op with a real model
            if runs:
                log.info("Seeded the demo with %d traced agent runs (scripted model)", runs)
        except Exception:  # the demo must still start if the scripted chat breaks
            log.exception("Could not seed demo agent runs")
    start_scheduler(settings)
    yield
    shutdown_scheduler()


app = FastAPI(title="ProjectPilot API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After", "X-Review-Id"],  # readable by the browser on cross-origin calls
)
app.include_router(agents_router)

# Lane A REST routers (every router carries its own /api prefix).
for _router in (
    auth.router,
    checklists.router,
    projects.router,
    scope.router,
    datasets.router,
    plan.router,
    proposals.router,
    submissions.router,
    faculty.router,
    public.router,
):
    app.include_router(_router)


def _demo_available() -> bool:
    """One-click demo sign-in is offered only outside production, with SEED_DEMO on, while every seeded demo
    account exists (a database that already had users is never seeded). Passwords are not checked here: bcrypt
    on a public, unauthenticated endpoint would be a cheap way to load the server."""
    s = get_settings()
    if not s.seed_demo or s.is_production:
        return False
    emails = [email for email, _, _ in DEMO_USERS]
    with Session(engine) as session:
        return len(session.exec(select(User.id).where(col(User.email).in_(emails))).all()) == len(emails)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "llm_configured": llm.llm_configured(),
        "llm_fake": fake_llm.fake_enabled() and not get_settings().is_production,
        # The landing and login pages offer one-click demo sign-in only while the seeded demo accounts exist.
        "demo": _demo_available(),
    }
