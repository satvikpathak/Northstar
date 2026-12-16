"""ML insights: novelty and nearest works per project, reranker score breakdowns, similar projects across
the cohort (faculty) and the latest offline evaluation results."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlmodel import col, select

from app.api.deps import CurrentUser, ProjectDep, SessionDep, StaffUser
from app.ml.encoder import get_encoder
from app.ml.novelty import project_novelty
from app.ml.service import score_breakdowns
from app.ml.settings import get_ml_settings, ml_parameters
from app.ml.similar import similar_pairs
from app.models import Role, User

router = APIRouter(prefix="/api", tags=["ml"])
log = logging.getLogger(__name__)

EVALS_LATEST = Path(__file__).resolve().parent.parent / "ml" / "eval_results" / "latest.json"
STAFF = (Role.faculty, Role.admin)


def _unavailable(exc: Exception) -> HTTPException:
    log.exception("ML insight failed")
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"The embedding model is unavailable: {exc}")


@router.get("/projects/{project_id}/insights")
def project_insights(project: ProjectDep, session: SessionDep, user: CurrentUser) -> dict[str, Any]:
    """Novelty against the project's saved papers, the nearest works and similar projects in the cohort.

    Students only see how many other projects look similar (other teams' projects stay private); staff see
    which ones.
    """
    try:
        novelty = project_novelty(session, project)
        pairs = similar_pairs(session)
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        raise _unavailable(exc) from exc
    mine = [p for p in pairs if project.id in (p["a"]["id"], p["b"]["id"])]
    similar: dict[str, Any] = {
        "threshold": get_ml_settings().similar_threshold,
        "count": len(mine),
        "max_similarity": max((p["similarity"] for p in mine), default=None),
    }
    if user.role in STAFF:
        similar["projects"] = [
            {
                **(p["b"] if p["a"]["id"] == project.id else p["a"]),
                "similarity": p["similarity"],
                "shared_terms": p["shared_terms"],
            }
            for p in mine
        ]
    return {
        "project_id": project.id,
        "model": get_encoder().name,
        "novelty": {k: v for k, v in novelty.items() if k != "nearest_works"},
        "nearest_works": novelty["nearest_works"],
        "similar_projects": similar,
    }


@router.get("/projects/{project_id}/ml/scores")
def project_scores(project: ProjectDep, session: SessionDep) -> dict[str, Any]:
    """How the hybrid reranker scored each dataset and paper (every component, for the score tooltip)."""
    weights = get_ml_settings()
    return {
        "weights": {"semantic": weights.w_semantic, "bm25": weights.w_lexical, "prior": weights.w_prior},
        **score_breakdowns(session, project.id),
    }


@router.get("/faculty/similar-projects")
def faculty_similar_projects(
    session: SessionDep,
    _: StaffUser,
    threshold: float | None = Query(default=None, ge=0.0, le=1.0),
) -> dict[str, Any]:
    try:
        pairs = similar_pairs(session, threshold)
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        raise _unavailable(exc) from exc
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
