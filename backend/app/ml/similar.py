"""Similar-project detection across the cohort (possible overlap or duplication).

Reads only stored project embeddings: a GET never encodes the cohort or writes to the database. A project's
embedding is (re)computed in a background step (``refresh_project_vectors``) after its page or the faculty
view is loaded, and whenever its datasets or papers are rescored; until then the project is left out and
reported as not yet indexed.

The cohort matrix is cached in-process and rebuilt only when the set of stored project vectors changes
(another project indexed, a text re-embedded, a project deleted). At most ``ML_SIMILAR_MAX_PROJECTS`` newest
projects are compared, so the faculty view's pairwise matrix stays bounded.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from sqlmodel import Session, col, select

from app.ml.encoder import Encoder, get_encoder
from app.ml.models import Embedding
from app.ml.service import project_text
from app.ml.settings import get_ml_settings
from app.ml.store import ensure_items, from_bytes, stored_vectors
from app.ml.text import tokenize
from app.models import Project

log = logging.getLogger(__name__)


def shared_terms(a: str, b: str, limit: int = 6) -> list[str]:
    """Content words both texts use, most frequent first: a human-readable reason for the match."""
    ta, tb = tokenize(a), tokenize(b)
    common = set(ta) & set(tb)
    counts = {t: ta.count(t) + tb.count(t) for t in common}
    return [t for t, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


@dataclass(frozen=True)
class Cohort:
    key: tuple
    ids: list[int]
    matrix: np.ndarray  # (n, dim) unit vectors, one per indexed project
    total: int  # projects considered (indexed or not)


_cache: dict[str, Cohort] = {}
_pairs_cache: dict[tuple, list[dict[str, Any]]] = {}
_cache_lock = threading.Lock()


def _newest_project_ids(session: Session, limit: int) -> list[int]:
    # The public demo's project is not part of the cohort (real staff never see it as a match).
    from app.services.public_demo import real_projects_clause

    query = select(Project.id).where(real_projects_clause()).order_by(col(Project.id).desc()).limit(limit)
    return list(session.exec(query))


def cohort(session: Session, model: str) -> Cohort:
    """Stored vectors of the newest ``similar_max_projects`` projects (cached until any of them changes)."""
    ids = _newest_project_ids(session, get_ml_settings().similar_max_projects)
    if not ids:
        return Cohort((), [], np.zeros((0, 0), np.float32), 0)
    meta = session.exec(
        select(Embedding.id, Embedding.owner_id, Embedding.text_hash)
        .where(
            Embedding.owner_type == "project",
            Embedding.model == model,
            Embedding.chunk_idx == 0,
            col(Embedding.owner_id).in_(ids),
        )
        .order_by(col(Embedding.owner_id))
    ).all()
    key = (model, len(ids), tuple((owner, h, rid) for rid, owner, h in meta))
    cached = _cache.get(model)
    if cached is not None and cached.key == key:
        return cached
    rows = session.exec(select(Embedding).where(col(Embedding.id).in_([rid for rid, _, _ in meta]))).all()
    by_owner = {r.owner_id: from_bytes(r.vector) for r in rows}
    owners = [owner for _, owner, _ in meta if owner in by_owner]
    matrix = np.vstack([by_owner[o] for o in owners]) if owners else np.zeros((0, 0), np.float32)
    built = Cohort(key, owners, matrix, len(ids))
    with _cache_lock:
        _cache[model] = built
    return built


def project_vector_readonly(
    session: Session, project: Project, encoder: Encoder | None = None
) -> tuple[np.ndarray, bool]:
    """The project's embedding without writing: the stored one if it matches the current text, otherwise
    computed in memory. The flag is True when the stored vector is missing or stale (needs a refresh)."""
    encoder = encoder or get_encoder()
    assert project.id is not None
    text = project_text(session, project)
    vectors, stale = stored_vectors(session, "project", [(project.id, text)], encoder.name)
    if stale:
        return encoder.encode([text])[0], True
    return vectors[project.id], False


def similar_to(
    session: Session, project: Project, vector: np.ndarray, threshold: float, model: str
) -> list[tuple[int, float]]:
    """Other indexed projects whose similarity to ``vector`` is at or above the threshold, best first."""
    group = cohort(session, model)
    if not group.ids:
        return []
    sims = group.matrix @ vector
    hits = [
        (pid, float(s))
        for pid, s in zip(group.ids, sims, strict=True)
        if pid != project.id and s >= threshold
    ]
    return sorted(hits, key=lambda h: -h[1])


def similar_pairs(
    session: Session, threshold: float | None = None, encoder: Encoder | None = None
) -> dict[str, Any]:
    """Every pair of indexed projects at or above the threshold, most similar first (faculty view).

    Read-only. Returns the pairs plus how many projects were compared and how many still wait for their
    embedding (``pending``). The pair list is cached until the cohort or the threshold changes.
    """
    settings = get_ml_settings()
    threshold = settings.similar_threshold if threshold is None else threshold
    encoder = encoder or get_encoder()
    group = cohort(session, encoder.name)
    info = {"compared": len(group.ids), "pending": group.total - len(group.ids)}
    cache_key = (group.key, threshold)
    if cache_key in _pairs_cache:
        return {"pairs": _copy_pairs(_pairs_cache[cache_key]), **info}
    pairs: list[dict[str, Any]] = []
    if len(group.ids) >= 2:
        sims = group.matrix @ group.matrix.T
        upper = np.triu(sims >= threshold, k=1)
        found = [(int(i), int(j), float(sims[i, j])) for i, j in zip(*np.nonzero(upper), strict=True)]
        involved = {group.ids[i] for i, _, _ in found} | {group.ids[j] for _, j, _ in found}
        projects = {p.id: p for p in session.exec(select(Project).where(col(Project.id).in_(involved)))}
        texts = {pid: project_text(session, p) for pid, p in projects.items()}
        for i, j, sim in found:
            a, b = projects.get(group.ids[i]), projects.get(group.ids[j])
            if a is None or b is None:
                continue
            pairs.append(
                {
                    "a": {"id": a.id, "title": a.title, "owner_id": a.owner_id},
                    "b": {"id": b.id, "title": b.title, "owner_id": b.owner_id},
                    "similarity": round(sim, 4),
                    "shared_terms": shared_terms(texts[a.id], texts[b.id]),
                }
            )
        pairs.sort(key=lambda p: -p["similarity"])
    with _cache_lock:
        _pairs_cache.clear()  # only the latest cohort is worth keeping
        _pairs_cache[cache_key] = pairs
    return {"pairs": _copy_pairs(pairs), **info}


def _copy_pairs(pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copies down to the a/b dicts, so callers may edit them without touching the cache."""
    return [{**p, "a": dict(p["a"]), "b": dict(p["b"])} for p in pairs]


def stale_project_ids(session: Session, limit: int | None = None) -> list[int]:
    """Projects (newest first, bounded) whose stored embedding is missing or older than their text."""
    model = get_encoder().name
    limit = limit or get_ml_settings().similar_max_projects
    from app.services.public_demo import real_projects_clause

    query = select(Project).where(real_projects_clause()).order_by(col(Project.id).desc()).limit(limit)
    projects = list(session.exec(query))
    items = [(p.id, project_text(session, p)) for p in projects]
    _, stale = stored_vectors(session, "project", items, model)
    return [pid for pid, _ in stale]


def refresh_project_vectors(project_ids: list[int] | None = None) -> int:
    """Background task: (re)compute project embeddings (detached while the model is still loading).

    Returns how many were refreshed, or 0 when the work was handed to a waiting thread."""
    from app.ml.warmup import run_when_ready

    return run_when_ready(_refresh_project_vectors, project_ids) or 0


def _refresh_project_vectors(project_ids: list[int] | None = None) -> int:
    """Background step: (re)compute and store the embeddings of these projects (or of every stale one).

    Opens its own session; never raises (a failure only delays the similar-project view). Returns how many
    projects were refreshed.
    """
    from app.db import engine  # local import: keeps this module importable without a database
    from app.ml.warmup import wait_for_model

    if not wait_for_model(get_ml_settings().background_wait_seconds):
        log.warning("Skipped refreshing project embeddings: the embedding model is not available")
        return 0
    try:
        with Session(engine, expire_on_commit=False) as session:
            ids = stale_project_ids(session) if project_ids is None else project_ids
            done = 0
            for pid in ids:
                project = session.get(Project, pid)
                if project is None:
                    continue
                ensure_items(session, "project", [(pid, project_text(session, project))], pid)
                session.commit()
                done += 1
            return done
    except Exception:  # noqa: BLE001
        log.exception("Refreshing project embeddings failed")
        return 0
