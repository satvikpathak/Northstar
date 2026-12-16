"""Similar-project detection across the cohort (possible overlap or duplication), for faculty."""

from __future__ import annotations

from typing import Any

import numpy as np
from sqlmodel import Session, col, select

from app.ml.encoder import Encoder, get_encoder
from app.ml.service import project_text
from app.ml.settings import get_ml_settings
from app.ml.store import ensure_items
from app.ml.text import tokenize
from app.models import Project


def shared_terms(a: str, b: str, limit: int = 6) -> list[str]:
    """Content words both texts use, most frequent first: a human-readable reason for the match."""
    ta, tb = tokenize(a), tokenize(b)
    common = set(ta) & set(tb)
    counts = {t: ta.count(t) + tb.count(t) for t in common}
    return [t for t, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


def similar_pairs(
    session: Session, threshold: float | None = None, encoder: Encoder | None = None
) -> list[dict[str, Any]]:
    """Every pair of projects whose cosine similarity is at or above the threshold, most similar first."""
    settings = get_ml_settings()
    threshold = settings.similar_threshold if threshold is None else threshold
    encoder = encoder or get_encoder()
    projects = list(session.exec(select(Project).order_by(col(Project.id))))
    if len(projects) < 2:
        return []
    texts = {p.id: project_text(session, p) for p in projects}
    vectors: dict[int, np.ndarray] = {}
    for p in projects:  # one owner per project: project_id must be its own id for erasure
        vectors.update(ensure_items(session, "project", [(p.id, texts[p.id])], p.id, encoder))
    session.commit()
    matrix = np.vstack([vectors[p.id] for p in projects])
    sims = matrix @ matrix.T
    pairs = []
    for i in range(len(projects)):
        for j in range(i + 1, len(projects)):
            sim = float(sims[i, j])
            if sim >= threshold:
                a, b = projects[i], projects[j]
                pairs.append(
                    {
                        "a": {"id": a.id, "title": a.title, "owner_id": a.owner_id},
                        "b": {"id": b.id, "title": b.title, "owner_id": b.owner_id},
                        "similarity": round(sim, 4),
                        "shared_terms": shared_terms(texts[a.id], texts[b.id]),
                    }
                )
    pairs.sort(key=lambda p: -p["similarity"])
    return pairs
