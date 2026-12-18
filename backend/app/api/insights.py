"""ML insights: novelty and nearest works per project, reranker score breakdowns, similar projects across
the cohort (faculty) and the latest offline evaluation results.

The GET endpoints here never write to the database. Vectors that are missing or stale are computed in memory
for the response and stored by a background task afterwards.

Called by: the frontend (lib/ml.ts: novelty card, similar projects, Evaluation page) through app.main.
Calls: app.ml (novelty, similar, service, refresh, settings, warmup). The model-running endpoints are
limited per user (api.deps.MLRateLimit).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlmodel import col, select

from app.api.deps import CurrentUser, MLRateLimit, ProjectDep, SessionDep, StaffUser
from app.ml.encoder import get_encoder
from app.ml.novelty import project_novelty
from app.ml.refresh import refresh_project_ml
from app.ml.service import project_text, score_breakdowns, scores_stale
from app.ml.settings import get_ml_settings, ml_parameters
from app.ml.similar import refresh_project_vectors, shared_terms, similar_pairs, similar_to
from app.ml.warmup import model_status, wait_for_model
from app.models import Project, Role, User
from app.services import public_demo

router = APIRouter(prefix="/api", tags=["ml"])
log = logging.getLogger(__name__)

EVALS_LATEST = Path(__file__).resolve().parent.parent / "ml" / "eval_results" / "latest.json"
STAFF = (Role.faculty, Role.admin)
STAFF_LIST_LIMIT = 20  # similar projects listed by name for staff on one project page
UNAVAILABLE = "The local embedding model is unavailable right now; try again later."
LOADING = "The local embedding model is still loading after a restart; try again in a few seconds."


def novelty_calibration() -> dict[str, Any] | None:
    """How the novelty bands were calibrated, from the committed evaluation (evals/run_evals.py): the number
    of ideas, so the UI never types it. None when no evaluation is shipped."""
    try:
        ideas = json.loads(EVALS_LATEST.read_text(encoding="utf-8"))["novelty"]["ideas"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {"ideas": ideas} if isinstance(ideas, int) else None


def _unavailable() -> HTTPException:
    """503 with a generic message; the exception itself goes to the server log only."""
    log.exception("ML insight failed")
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE)


@router.get("/projects/{project_id}/insights", dependencies=[MLRateLimit])
def project_insights(
    project: ProjectDep, session: SessionDep, user: CurrentUser, background: BackgroundTasks
) -> dict[str, Any]:
    """Novelty against the project's saved papers, the nearest works and similar projects in the cohort.

    Students only see how many other projects look similar: no titles, ids or similarity values, so the
    endpoint cannot be used to probe other teams' ideas. Staff also see which projects and how similar.
    """
    settings = get_ml_settings()
    if not wait_for_model(settings.model_wait_seconds):
        if model_status() == "loading":
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, LOADING, headers={"Retry-After": "5"})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE)
    try:
        encoder = get_encoder()
        novelty = project_novelty(session, project, encoder)
        vector = novelty.pop("project_vector")
        hits = similar_to(session, project, vector, settings.similar_threshold, encoder.name)
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        raise _unavailable() from exc
    if novelty.pop("needs_refresh"):
        background.add_task(refresh_project_ml, project.id)
    if public_demo.is_demo_user(user):  # the demo compares itself with demo projects only
        demo_projects = set(session.exec(select(Project.id).where(public_demo.demo_projects_clause())).all())
        hits = [(pid, sim) for pid, sim in hits if pid in demo_projects]
    similar: dict[str, Any] = {"threshold": settings.similar_threshold, "count": len(hits)}
    if user.role in STAFF and hits and not public_demo.is_demo_user(user):
        sims = dict(hits[:STAFF_LIST_LIMIT])
        others = session.exec(select(Project).where(col(Project.id).in_(list(sims)))).all()
        mine = project_text(session, project)
        similar["projects"] = sorted(
            (
                {
                    "id": p.id,
                    "title": p.title,
                    "similarity": round(sims[p.id], 4),
                    "shared_terms": shared_terms(mine, project_text(session, p)),
                }
                for p in others
            ),
            key=lambda p: -p["similarity"],
        )
    return {
        "project_id": project.id,
        "model": encoder.name,
        "novelty": {k: v for k, v in novelty.items() if k != "nearest_works"}
        | {"calibration": novelty_calibration()},
        "nearest_works": novelty["nearest_works"],
        "similar_projects": similar,
    }


@router.get("/projects/{project_id}/ml/scores")
def project_scores(project: ProjectDep, session: SessionDep, background: BackgroundTasks) -> dict[str, Any]:
    """How the hybrid reranker scored each dataset and paper (every component, for the score tooltip).

    ``stale`` is True when the project text, the candidate set or the reranker settings changed since the
    scores were computed; a background step then recomputes them (the next read shows the new scores).
    """
    weights = get_ml_settings()
    stale = scores_stale(session, project)
    if stale:
        background.add_task(refresh_project_ml, project.id)
    return {
        "weights": {"semantic": weights.w_semantic, "bm25": weights.w_lexical, "prior": weights.w_prior},
        "stale": stale,
        **score_breakdowns(session, project.id),
    }


@router.get("/faculty/similar-projects", dependencies=[MLRateLimit])
def faculty_similar_projects(
    session: SessionDep,
    user: StaffUser,
    background: BackgroundTasks,
    threshold: float | None = Query(default=None, ge=0.0, le=1.0),
) -> dict[str, Any]:
    """Pairs of similar projects from the stored project embeddings (cached; bounded to the newest
    ML_SIMILAR_MAX_PROJECTS projects). Projects not indexed yet are counted in ``pending`` and indexed by a
    background step after this response."""
    if public_demo.is_demo_user(user):  # the demo cohort is the demo project alone: nothing to pair
        compared = len(session.exec(select(Project.id).where(public_demo.demo_projects_clause())).all())
        return {
            "model": get_encoder().name,
            "threshold": get_ml_settings().similar_threshold if threshold is None else threshold,
            "pairs": [],
            "compared": compared,
            "pending": 0,
        }
    try:
        result = similar_pairs(session, threshold)
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        raise _unavailable() from exc
    if result["pending"]:  # edits refresh their own project; only never-indexed projects need this
        background.add_task(refresh_project_vectors)
    pairs = result["pairs"]
    owner_ids = {p[side]["owner_id"] for p in pairs for side in ("a", "b")}
    names = (
        {u.id: u.name for u in session.exec(select(User).where(col(User.id).in_(owner_ids)))}
        if owner_ids
        else {}
    )
    for p in pairs:
        for side in ("a", "b"):
            p[side]["owner"] = names.get(p[side].pop("owner_id"))
    return {
        "model": get_encoder().name,
        "threshold": get_ml_settings().similar_threshold if threshold is None else threshold,
        "pairs": pairs,
        "compared": result["compared"],
        "pending": result["pending"],
    }


@router.get("/evals/latest")
def evals_latest(_: CurrentUser) -> dict[str, Any]:
    """The most recent offline evaluation (written by evals/run_evals.py)."""
    parameters = ml_parameters()  # the values this server uses right now (app/config.py + env)
    if not EVALS_LATEST.exists():
        return {
            "available": False,
            "message": "No evaluation has been run yet: python evals/run_evals.py",
            "parameters": parameters,
        }
    return {
        "available": True,
        **json.loads(EVALS_LATEST.read_text(encoding="utf-8")),
        "parameters": parameters,
    }
