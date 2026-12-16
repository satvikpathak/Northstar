"""Novelty of a project idea against the related work retrieved for it.

This measures closeness to the papers saved for this project (what the Dataset Scout found), not novelty
against all literature: an idea can look new only because the close work was never retrieved.

closeness s = (max similarity + mean of the top-k similarities) / 2 over the project's saved papers;
novelty = 1 - s, reported 0-100 with a band (Low / Medium / High) from the thresholds in app/config.py
(calibration: evals/results/novelty.json). With no saved papers the band is "Unknown".
"""

from __future__ import annotations

from typing import Any

import numpy as np
from sqlmodel import Session, col, select

from app.ml.encoder import Encoder, get_encoder
from app.ml.service import paper_text, project_text
from app.ml.settings import MLSettings, get_ml_settings
from app.ml.store import cosine_top_k, stored_vectors
from app.models import Paper, Project


def novelty_from_sims(sims: list[float], settings: MLSettings) -> dict[str, Any]:
    """Turn the idea's cosine similarities to its related works into a novelty band.

    closeness = (best similarity + mean of the top-k similarities) / 2. Very close saved work means the idea
    is less new: Low at closeness >= novelty_low_at, High below novelty_high_below, Medium (unclear) between.
    The 0-100 score is 100 x (1 - closeness).
    """
    if not sims:
        return {
            "band": "Unknown",
            "score": None,
            "closeness": None,
            "max_similarity": None,
            "top_k_mean": None,
        }
    ordered = sorted(sims, reverse=True)
    k = max(1, settings.novelty_top_k)
    top_mean = float(np.mean(ordered[:k]))
    closeness = (ordered[0] + top_mean) / 2
    if closeness >= settings.novelty_low_at:
        band = "Low"
    elif closeness < settings.novelty_high_below:
        band = "High"
    else:
        band = "Medium"
    return {
        "band": band,
        "score": round(100 * (1 - closeness)),
        "closeness": round(closeness, 4),
        "max_similarity": round(ordered[0], 4),
        "top_k_mean": round(top_mean, 4),
    }


def _vectors_readonly(
    session: Session, owner_type: str, items: list[tuple[int, str]], encoder: Encoder
) -> tuple[dict[int, np.ndarray], bool]:
    """Stored vectors where they are current, the rest encoded in memory (nothing is written)."""
    vectors, stale = stored_vectors(session, owner_type, items, encoder.name)
    if stale:
        vectors.update(zip([i for i, _ in stale], encoder.encode([t for _, t in stale]), strict=True))
    return vectors, bool(stale)


def project_novelty(
    session: Session, project: Project, encoder: Encoder | None = None, limit: int = 5
) -> dict[str, Any]:
    """Novelty of the project's current idea against its saved papers, with the ``limit`` nearest ones.

    Read-only: missing or stale vectors are computed in memory and ``needs_refresh`` tells the caller to
    store them in a background step (``app.ml.refresh.refresh_project_ml``).
    """
    settings = get_ml_settings()
    encoder = encoder or get_encoder()
    assert project.id is not None
    papers = list(session.exec(select(Paper).where(Paper.project_id == project.id).order_by(col(Paper.id))))
    qvecs, q_stale = _vectors_readonly(
        session, "project", [(project.id, project_text(session, project))], encoder
    )
    query = qvecs[project.id]
    vecs, p_stale = _vectors_readonly(session, "paper", [(p.id, paper_text(p)) for p in papers], encoder)
    matrix = np.vstack([vecs[p.id] for p in papers]) if papers else np.zeros((0, len(query)), np.float32)
    ranked = cosine_top_k(query, matrix, len(papers))
    result = novelty_from_sims([s for _, s in ranked], settings)
    result["compared_with"] = len(papers)
    result["needs_refresh"] = q_stale or p_stale
    result["project_vector"] = query
    result["nearest_works"] = [
        {
            "paper_id": papers[i].id,
            "title": papers[i].title,
            "url": papers[i].url,
            "year": papers[i].year,
            "similarity": round(sim, 4),
        }
        for i, sim in ranked[:limit]
    ]
    result["thresholds"] = {
        "low_at": settings.novelty_low_at,
        "high_below": settings.novelty_high_below,
        "top_k": settings.novelty_top_k,
    }
    result["method"] = (
        f"{encoder.name} cosine similarity between the project (idea + scope) and each saved paper "
        "(title + abstract, or the agent's summary when no abstract was recorded); "
        f"closeness = mean(max, top-{settings.novelty_top_k} mean); "
        "novelty = 1 - closeness."
    )
    if not papers:
        result["note"] = "No related work saved yet. Ask the Dataset Scout to find papers first."
    return result
