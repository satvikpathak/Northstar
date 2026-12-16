"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session

from app.agents import fake_llm, llm
from app.agents.runtime import fail_interrupted_runs
from app.agents.schema import upgrade_agent_tables
from app.agents.seed import ensure_agent_configs
from app.api import (
    auth,
    checklists,
    datasets,
    faculty,
    plan,
    projects,
    proposals,
    scope,
    submissions,
    trained_models,
)
from app.api.agents_routes import router as agents_router
from app.api.insights import router as ml_router
from app.config import get_settings
from app.db import engine, init_db
from app.ml.schema import upgrade_ml_tables
from app.ml.warmup import start_warmup
from app.seeds.loader import seed_checklists, seed_demo
from app.services import spend_ledger
from app.services.scheduler import shutdown_scheduler, start_scheduler

settings = get_settings()
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    upgrade_agent_tables(engine)
    upgrade_ml_tables(engine)
    spend_ledger.backfill_from_runs(engine)  # once, when the spend ledger is new; under the ledger lock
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
    start_scheduler(settings)
    if get_settings().ml_warmup:
        start_warmup()  # the model loads in the background; requests fall back until it is ready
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
    trained_models.router,
    ml_router,
):
    app.include_router(_router)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "llm_configured": llm.llm_configured(),
        "llm_fake": fake_llm.fake_enabled() and not get_settings().is_production,
    }
