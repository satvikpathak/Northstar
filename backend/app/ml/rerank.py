"""Hybrid reranking of dataset and paper candidates.

final = w_semantic * semantic + w_lexical * bm25 + w_prior * prior, every component in [0, 1]:

- semantic: cosine similarity between the project (idea + scope) and the candidate text, rescaled from
  [sim_floor, sim_ceil] to [0, 1].
- bm25: Okapi BM25 of the project text against the candidate set, divided by the best score in the set.
- prior: mean of the metadata signals that are known: link verified, licence openness, popularity
  (downloads or citations, log-scaled) and recency (papers).

No weights are learned; they are set in MLSettings and reported with a sensitivity sweep in the evals.

Called by: app.ml.service (rescore_project) and app.ml.prior (rescale).
Calls: app.ml.bm25, app.ml.text, app.ml.settings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.ml.bm25 import BM25, normalise
from app.ml.settings import MLSettings, get_ml_settings
from app.ml.text import tokenize

# Licence openness for reuse in a student project (1 = permissive, low = restrictive or unclear).
_OPEN = ("cc0", "pddl", "mit", "apache", "bsd", "cc-by-4", "cc-by-3", "cc-by-2", "odc-by", "unlicense")
_SHARE_ALIKE = ("cc-by-sa", "odbl", "gpl", "lgpl", "openrail", "cdla-sharing")
_RESTRICTED = ("nc", "nd", "research", "academic", "non-commercial", "noncommercial")

# Popularity scales and the recency horizon are ml_downloads_scale, ml_citations_scale and ml_recency_years in
# app/config.py: popularity = log1p(value) / log1p(scale), capped at 1.0 (1M downloads -> 1.0).


def licence_openness(licence: str | None) -> float | None:
    """How freely a dataset can be used: 1.0 open, 0.8 share-alike, 0.5 other/custom, 0.3 restricted
    (non-commercial, research-only), None when the licence is unknown."""
    text = (licence or "").strip().lower()
    if not text or text in ("unknown", "n/a", "none"):
        return None
    if any(t in text for t in _RESTRICTED) and "cc0" not in text:
        return 0.3
    if any(t in text for t in _SHARE_ALIKE):
        return 0.8
    if any(t in text for t in _OPEN) or text in ("cc-by", "cc-by-4.0", "public domain"):
        return 1.0
    return 0.5  # "other" or a custom licence: needs reading


def popularity(value: int | None, kind: str) -> float | None:
    if value is None or value < 0:
        return None
    settings = get_ml_settings()
    scale = settings.downloads_scale if kind == "dataset" else settings.citations_scale
    return min(math.log1p(value) / math.log1p(scale), 1.0)


def recency(year: int | None, this_year: int) -> float | None:
    if not year:
        return None
    horizon = get_ml_settings().recency_years
    return float(min(max(1 - (this_year - year) / horizon, 0.0), 1.0))


def rescale(sim: float, settings: MLSettings) -> float:
    span = settings.sim_ceil - settings.sim_floor
    return float(min(max((sim - settings.sim_floor) / span, 0.0), 1.0))


@dataclass
class Candidate:
    id: int | str
    kind: str  # dataset | paper
    text: str
    link_ok: bool | None = None
    licence: str | None = None
    popularity: int | None = None  # downloads (datasets) or citations (papers)
    year: int | None = None


def candidate_prior(c: Candidate, this_year: int) -> tuple[float, dict[str, float | None]]:
    """Metadata prior in [0, 1]: the mean of the known parts (popularity; link and licence for datasets,
    recency for papers), or 0.5 when nothing is known."""
    parts: dict[str, float | None] = {"popularity": popularity(c.popularity, c.kind)}
    if c.kind == "dataset":
        parts["link"] = None if c.link_ok is None else (1.0 if c.link_ok else 0.0)
        parts["licence"] = licence_openness(c.licence)
    else:
        parts["recency"] = recency(c.year, this_year)
    known = [v for v in parts.values() if v is not None]
    return (sum(known) / len(known) if known else 0.5), parts


def rank(
    query_text: str,
    candidates: list[Candidate],
    query_vec: np.ndarray | None,
    cand_vecs: np.ndarray | None,
    this_year: int,
    settings: MLSettings | None = None,
    weights: tuple[float, float, float] | None = None,
) -> list[dict[str, Any]]:
    """Score every candidate. Returns one breakdown dict per candidate, in input order.

    ``query_vec``/``cand_vecs`` may be None to score without the semantic component (weight renormalised).
    """
    settings = settings or get_ml_settings()
    w_sem, w_lex, w_pri = weights or (settings.w_semantic, settings.w_lexical, settings.w_prior)
    if query_vec is None or cand_vecs is None:
        w_sem = 0.0
    total = w_sem + w_lex + w_pri or 1.0  # weights need not sum to 1: dividing keeps final in [0, 1]
    bm25 = BM25([tokenize(c.text) for c in candidates], k1=settings.bm25_k1, b=settings.bm25_b)
    lexical_raw = bm25.scores(tokenize(query_text))
    lexical = normalise(lexical_raw)
    sims = (cand_vecs @ query_vec).tolist() if w_sem else [0.0] * len(candidates)
    out = []
    for i, c in enumerate(candidates):
        prior, parts = candidate_prior(c, this_year)
        semantic = rescale(sims[i], settings) if w_sem else 0.0
        final = (w_sem * semantic + w_lex * lexical[i] + w_pri * prior) / total
        out.append(
            {
                "id": c.id,
                "score": round(final, 4),
                "fit_score": round(100 * final),
                "semantic": round(semantic, 4),
                "cosine": round(sims[i], 4),
                "bm25": round(lexical[i], 4),
                "bm25_raw": round(lexical_raw[i], 4),
                "prior": round(prior, 4),
                "prior_parts": {k: (None if v is None else round(v, 4)) for k, v in parts.items()},
                "weights": {"semantic": w_sem / total, "bm25": w_lex / total, "prior": w_pri / total},
            }
        )
    return out
