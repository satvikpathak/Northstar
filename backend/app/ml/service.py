"""Database-facing ML services: item texts, rescoring a project's candidates, reading score breakdowns.

Called by: app.api.datasets (fit scores), app.agents.tools.library, app.ml.refresh, app.ml.novelty,
    app.ml.similar, app.api.insights.
Calls: app.ml.rerank (rank), app.ml.encoder, app.ml.store, app.ml.runner, app.models.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import update
from sqlmodel import Session, col, select

from app.agents.tools.project import latest_scope
from app.ml.encoder import Encoder, get_encoder
from app.ml.models import MLScore
from app.ml.rerank import Candidate, rank
from app.ml.settings import get_ml_settings
from app.ml.store import ensure_items, text_hash
from app.models import DatasetCandidate, Paper, Project, utcnow

log = logging.getLogger(__name__)


def project_text(session: Session, project: Project) -> str:
    """What the project is about: title, idea and the current scope's problem statement and objectives.

    The current scope is the accepted version (``latest_scope``), the same one the project overview shows.
    """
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
    """Title and the real abstract (from the search tool). Only a paper saved without a search result falls
    back to the agent's summary, which is LLM-written and therefore a weaker signal."""
    return ". ".join(x for x in (p.title, p.abstract or p.summary) if x)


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
    fingerprint = score_fingerprint(session, project, datasets, papers, merged, encoder.name)
    dvecs = ensure_items(session, "dataset", [(d.id, dataset_text(d)) for d in datasets], pid, encoder)
    pvecs = ensure_items(session, "paper", [(p.id, paper_text(p)) for p in papers], pid, encoder)
    candidates, vectors = _candidates(datasets, papers, merged, dvecs, pvecs)
    query = project_text(session, project)
    query_vec = project_vector(session, project, encoder)
    results = rank(query, candidates, query_vec, np.vstack(vectors), datetime.now(UTC).year)
    if not lock_scores(session, pid):  # erased while the model was encoding: write nothing
        session.rollback()
        return []
    # Another rescore may have committed since ``stored`` was read (an agent save with Hub downloads, say):
    # merge onto the rows as they are now, so its inputs are kept. If they differ from what this score used,
    # the fingerprint no longer matches and the next refresh recomputes with them.
    fresh = _stored_scores(session, pid)
    alive = _alive_owners(session, pid)
    results = [r for r in results if _key(r["id"]) in alive]
    _store_results(
        session,
        pid,
        results,
        fresh,
        _merge_inputs(fresh, inputs or {}),
        {f"dataset:{d.id}": d for d in datasets},
        fingerprint,
    )
    _drop_orphan_scores(session, pid)
    session.commit()
    return results


def lock_scores(session: Session, project_id: int) -> bool:
    """Serialize score writes of one project until this transaction ends; False if the project is gone.

    Postgres: ``FOR NO KEY UPDATE`` on the project row (a second rescore and a project DELETE wait; the
    embedding writers' ``FOR KEY SHARE`` does not). SQLite: a no-op UPDATE takes the database write lock.
    """
    if session.get_bind().dialect.name == "postgresql":
        # key_share without read renders FOR NO KEY UPDATE
        query = select(Project.id).where(Project.id == project_id).with_for_update(key_share=True)
        return session.exec(query).first() is not None
    result = session.exec(update(Project).where(col(Project.id) == project_id).values(id=Project.id))
    return result.rowcount > 0


def _key(result_id: str) -> Key:
    owner_type, raw_id = str(result_id).split(":", 1)
    return owner_type, int(raw_id)


def _stored_scores(session: Session, project_id: int) -> dict[Key, MLScore]:
    query = select(MLScore).where(MLScore.project_id == project_id).execution_options(populate_existing=True)
    return {(s.owner_type, s.owner_id): s for s in session.exec(query)}


def _alive_owners(session: Session, project_id: int) -> set[Key]:
    """Datasets and papers that still exist, locked against deletion until commit (Postgres)."""
    alive: set[Key] = set()
    for owner_type, model in (("dataset", DatasetCandidate), ("paper", Paper)):
        query = (
            select(model.id).where(model.project_id == project_id).with_for_update(read=True, key_share=True)
        )
        alive |= {(owner_type, i) for i in session.exec(query)}
    return alive


def _drop_orphan_scores(session: Session, project_id: int) -> None:
    """Remove score rows whose dataset or paper is gone (SQLite has no row locks to prevent the race)."""
    session.flush()
    alive = _alive_owners(session, project_id)
    for (owner_type, owner_id), row in _stored_scores(session, project_id).items():
        if (owner_type, owner_id) not in alive:
            session.delete(row)


Key = tuple[str, int]


def score_fingerprint(
    session: Session,
    project: Project,
    datasets: list[DatasetCandidate],
    papers: list[Paper],
    inputs: dict[Key, dict[str, Any]],
    model: str,
) -> str:
    """Hash of every input of a project's scores. BM25 is normalised over the candidate set, so the set itself
    (ids and texts of all candidates) is part of it, not just the candidate's own text."""
    settings = get_ml_settings()
    # Changing a weight, the rescale range or any text changes this hash, and a new hash triggers a rescore.
    payload = {
        "model": model,
        "weights": [settings.w_semantic, settings.w_lexical, settings.w_prior],
        "sim": [settings.sim_floor, settings.sim_ceil],
        "year": datetime.now(UTC).year,
        "project": text_hash(project_text(session, project)),
        "datasets": sorted(
            [
                d.id,
                text_hash(dataset_text(d)),
                d.link_ok,
                d.license,
                inputs.get(("dataset", d.id), {}).get("downloads"),
            ]
            for d in datasets
        ),
        "papers": sorted([p.id, text_hash(paper_text(p)), p.cited_by, p.year] for p in papers),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:32]


def scores_stale(session: Session, project: Project) -> bool:
    """True when any dataset or paper of the project has no score, or a score computed from other inputs."""
    pid = project.id
    datasets = list(session.exec(select(DatasetCandidate).where(DatasetCandidate.project_id == pid)))
    papers = list(session.exec(select(Paper).where(Paper.project_id == pid)))
    if not datasets and not papers:
        return False
    stored = {
        (s.owner_type, s.owner_id): s for s in session.exec(select(MLScore).where(MLScore.project_id == pid))
    }
    wanted = [("dataset", d.id) for d in datasets] + [("paper", p.id) for p in papers]
    if any(key not in stored for key in wanted):
        return True
    current = score_fingerprint(
        session, project, datasets, papers, _merge_inputs(stored, {}), get_encoder().name
    )
    return any(stored[key].fingerprint != current for key in wanted)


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
    fingerprint: str,
) -> None:
    """Save each score with its breakdown; a dataset's visible fit_score becomes the hybrid score."""
    now = utcnow()
    for result in results:
        key = _key(result["id"])
        owner_type = key[0]
        row = stored.get(key) or MLScore(owner_type=owner_type, owner_id=key[1], project_id=project_id)
        row.score = result["score"]
        row.components = {k: v for k, v in result.items() if k != "id"}
        row.inputs = inputs.get(key, {})
        row.fingerprint = fingerprint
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
    import asyncio

    from app.ml.runner import in_session, run_ml  # local import: runner is only needed by async callers
    from app.ml.warmup import wait_for_model

    if not await asyncio.to_thread(wait_for_model, get_ml_settings().model_wait_seconds):
        # The model is still loading: rescore later in a thread of its own that waits for it, with this
        # save's inputs (Hub downloads, the agent's estimate live only here). Returns False: not done yet.
        threading.Thread(
            target=_rescore_when_ready, args=(session.get_bind(), project_id, inputs), daemon=True
        ).start()
        return False
    return await run_ml(in_session, session.get_bind(), safe_rescore_by_id, project_id, inputs)


def _rescore_when_ready(bind, project_id: int, inputs: dict[tuple[str, int], dict[str, Any]]) -> bool:
    from app.ml.runner import in_session
    from app.ml.warmup import wait_for_model

    if not wait_for_model(get_ml_settings().background_wait_seconds):
        log.warning("Rescore of project %s dropped: the embedding model is not available", project_id)
        return False
    return in_session(bind, safe_rescore_by_id, project_id, inputs)


def ml_fit_scores(session: Session, project_id: int) -> dict[tuple[str, int], int | None]:
    """{(owner_type, owner_id): the fit score the reranker stored} for a project's datasets and papers."""
    rows = session.exec(select(MLScore).where(MLScore.project_id == project_id)).all()
    return {(row.owner_type, row.owner_id): (row.components or {}).get("fit_score") for row in rows}


def score_breakdowns(session: Session, project_id: int) -> dict[str, Any]:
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
