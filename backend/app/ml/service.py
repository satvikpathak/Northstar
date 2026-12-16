"""Database-facing ML services: item texts, rescoring a project's candidates, reading score breakdowns."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlmodel import Session, col, select

from app.agents.tools.project import latest_scope
from app.ml.encoder import Encoder, get_encoder
from app.ml.models import MLScore
from app.ml.rerank import Candidate, rank
from app.ml.store import ensure_items, lock_project
from app.models import DatasetCandidate, Paper, Project, utcnow

log = logging.getLogger(__name__)


def project_text(session: Session, project: Project) -> str:
    """What the project is about: title, idea and the latest scope's problem statement and objectives."""
    parts = [project.title, project.idea or ""]
    if project.id is not None:
        scope = latest_scope(session, project.id)
        if scope is not None:
            parts.append(scope.problem_statement or "")
            parts.extend(scope.objectives or [])
    return "\n".join(p.strip() for p in parts if p and p.strip())


def dataset_text(d: DatasetCandidate) -> str:
    # The agent's own rationale is left out on purpose: it states the LLM's judgement of fit.
    return ". ".join(p for p in (d.name, d.modality, d.description) if p)


def paper_text(p: Paper) -> str:
    return ". ".join(x for x in (p.title, p.summary) if x)


def project_vector(session: Session, project: Project, encoder: Encoder | None = None) -> np.ndarray:
    assert project.id is not None
    vecs = ensure_items(
        session, "project", [(project.id, project_text(session, project))], project.id, encoder
    )
    return vecs[project.id]


def rescore_project(
    session: Session,
    project: Project,
    inputs: dict[tuple[str, int], dict[str, Any]] | None = None,
    encoder: Encoder | None = None,
) -> list[dict[str, Any]]:
    """Recompute the hybrid score of every dataset and paper in the project and store the breakdowns.

    The datasets' ``fit_score`` becomes the hybrid score. ``inputs`` adds per-item facts from the save call
    (for example Hub downloads, the agent's own fit_score). Commits.
    """
    encoder = encoder or get_encoder()
    pid = project.id
    assert pid is not None
    datasets = list(session.exec(select(DatasetCandidate).where(DatasetCandidate.project_id == pid)))
    papers = list(session.exec(select(Paper).where(Paper.project_id == pid)))
    if not datasets and not papers:
        return []
    stored = {
        (s.owner_type, s.owner_id): s for s in session.exec(select(MLScore).where(MLScore.project_id == pid))
    }
    merged = _merge_inputs(stored, inputs or {})
    dvecs = ensure_items(session, "dataset", [(d.id, dataset_text(d)) for d in datasets], pid, encoder)
    pvecs = ensure_items(session, "paper", [(p.id, paper_text(p)) for p in papers], pid, encoder)
    candidates, vectors = _candidates(datasets, papers, merged, dvecs, pvecs)
    query = project_text(session, project)
    query_vec = project_vector(session, project, encoder)
    results = rank(query, candidates, query_vec, np.vstack(vectors), datetime.now(UTC).year)
    if not lock_project(session, pid):  # erased while the model was encoding: write nothing
        session.rollback()
        return []
    _store_results(session, pid, results, stored, merged, {f"dataset:{d.id}": d for d in datasets})
    session.commit()
    return results


Key = tuple[str, int]


def _merge_inputs(stored: dict[Key, MLScore], new: dict[Key, dict[str, Any]]) -> dict[Key, dict[str, Any]]:
    """Facts saved earlier (e.g. Hub downloads) plus the new ones; a new non-empty value wins."""
    merged = {key: dict(row.inputs or {}) for key, row in stored.items()}
    for key, extra in new.items():
        merged.setdefault(key, {}).update({k: v for k, v in extra.items() if v is not None})
    return merged


def _candidates(
    datasets: list[DatasetCandidate],
    papers: list[Paper],
    inputs: dict[Key, dict[str, Any]],
    dvecs: dict[int, np.ndarray],
    pvecs: dict[int, np.ndarray],
) -> tuple[list[Candidate], list[np.ndarray]]:
    """One reranker candidate (text + metadata) and its embedding per dataset and paper."""
    candidates: list[Candidate] = []
    vectors: list[np.ndarray] = []
    for d in datasets:
        downloads = inputs.get(("dataset", d.id), {}).get("downloads")
        popular = int(downloads) if isinstance(downloads, int | float) else None
        candidates.append(
            Candidate(f"dataset:{d.id}", "dataset", dataset_text(d), d.link_ok, d.license, popular)
        )
        vectors.append(dvecs[d.id])
    for p in papers:
        candidates.append(
            Candidate(f"paper:{p.id}", "paper", paper_text(p), popularity=p.cited_by, year=p.year)
        )
        vectors.append(pvecs[p.id])
    return candidates, vectors


def _store_results(
    session: Session,
    project_id: int,
    results: list[dict[str, Any]],
    stored: dict[Key, MLScore],
    inputs: dict[Key, dict[str, Any]],
    datasets: dict[str, DatasetCandidate],
) -> None:
    """Save each score with its breakdown; a dataset's visible fit_score becomes the hybrid score."""
    now = utcnow()
    for result in results:
        owner_type, raw_id = str(result["id"]).split(":", 1)
        key = (owner_type, int(raw_id))
        row = stored.get(key) or MLScore(owner_type=owner_type, owner_id=key[1], project_id=project_id)
        row.score = result["score"]
        row.components = {k: v for k, v in result.items() if k != "id"}
        row.inputs = inputs.get(key, {})
        row.updated_at = now
        session.add(row)
        if owner_type == "dataset":
            dataset = datasets[result["id"]]
            dataset.fit_score = int(result["fit_score"])
            session.add(dataset)


def safe_rescore(session: Session, project: Project, inputs: dict[tuple[str, int], dict[str, Any]]) -> bool:
    """Rescore, but never let an ML failure break the save that triggered it."""
    try:
        rescore_project(session, project, inputs)
        return True
    except Exception:  # noqa: BLE001
        log.exception("Reranking failed for project %s", project.id)
        session.rollback()
        return False


def safe_rescore_by_id(
    session: Session, project_id: int, inputs: dict[tuple[str, int], dict[str, Any]]
) -> bool:
    """``safe_rescore`` for a project id, in the caller's (usually a worker thread's own) session."""
    project = session.get(Project, project_id)
    return False if project is None else safe_rescore(session, project, inputs)


async def rescore_off_loop(
    session: Session, project_id: int, inputs: dict[tuple[str, int], dict[str, Any]]
) -> bool:
    """Rescore in the ML thread pool with its own session, so the event loop keeps serving requests.

    The caller must have committed what the rescoring should see.
    """
    from app.ml.runner import in_session, run_ml  # local import: runner is only needed by async callers

    return await run_ml(in_session, session.get_bind(), safe_rescore_by_id, project_id, inputs)


def score_breakdowns(session: Session, project_id: int) -> dict[str, dict[str, Any]]:
    """Stored score breakdowns of a project's datasets and papers, keyed by id, for the UI tooltip."""
    rows = session.exec(
        select(MLScore).where(MLScore.project_id == project_id).order_by(col(MLScore.id))
    ).all()
    out: dict[str, dict[str, Any]] = {"datasets": {}, "papers": {}}
    for row in rows:
        bucket = "datasets" if row.owner_type == "dataset" else "papers"
        out[bucket][str(row.owner_id)] = {
            "score": row.score,
            **row.components,
            "inputs": row.inputs,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
    return out
