"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session

from app.api import auth, checklists, datasets, faculty, plan, projects, proposals, scope, submissions
from app.config import get_settings
from app.db import engine, init_db
from app.seeds.loader import seed_checklists, seed_demo

settings = get_settings()
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with Session(engine) as session:
        seed_checklists(session)  # idempotent; keeps checklists edited in the Admin page
        if get_settings().seed_demo:
            if get_settings().environment == "production":
                # The demo accounts have a public password; never create them on a production database.
                log.warning("SEED_DEMO is ignored when ENVIRONMENT=production")
            else:
                seed_demo(session)  # only when the database has no users yet
    yield


app = FastAPI(title="ProjectPilot API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
):
    app.include_router(_router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "app": settings.app_name, "llm_configured": bool(settings.anthropic_api_key)}
