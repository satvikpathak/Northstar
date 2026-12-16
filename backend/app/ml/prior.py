"""Checklist-item pre-classifier: a deterministic, explainable prior status for each item, no LLM.

For one item and one submission:
- similarity: best cosine similarity between the item (title + description + evidence rule) and any
  submission chunk, rescaled to [0, 1] with the reranker's floor/ceiling;
- coverage: share of the item's content keywords that occur anywhere in the submission;
- signal (ML_PRIOR_SIGNAL): coverage, similarity, or combined = 0.5 * similarity + 0.5 * coverage;
  -> likely_met (>= prior_met_at), likely_missing (< prior_missing_below), otherwise unclear.
Thresholds are fitted on the synthetic gold submissions (evals/run_evals.py reports leave-one-out
accuracy); the reviewer agent sees the prior as a hint and must still check the evidence itself.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from app.ml.encoder import Encoder, get_encoder
from app.ml.evidence import IndexedChunks
from app.ml.rerank import rescale
from app.ml.settings import MLSettings, get_ml_settings
from app.ml.text import tokenize

LABELS = ("likely_met", "unclear", "likely_missing")
SIGNALS = ("coverage", "similarity", "combined")


# signal = weights["similarity"] * similarity + weights["coverage"] * coverage, per ML_PRIOR_SIGNAL variant.
SIGNAL_WEIGHTS: dict[str, dict[str, float]] = {
    "coverage": {"similarity": 0.0, "coverage": 1.0},
    "similarity": {"similarity": 1.0, "coverage": 0.0},
    "combined": {"similarity": 0.5, "coverage": 0.5},
}


def signal_weights(variant: str) -> dict[str, float]:
    """The weights of similarity and coverage in the signal under ``variant`` (shown with every prior)."""
    if variant not in SIGNAL_WEIGHTS:
        raise ValueError(f"Unknown ML_PRIOR_SIGNAL {variant!r} (use one of {', '.join(SIGNALS)})")
    return dict(SIGNAL_WEIGHTS[variant])


def signal_of(similarity: float, coverage: float, variant: str) -> float:
    """The pre-classifier's signal for one item under the chosen variant."""
    weights = signal_weights(variant)
    return weights["similarity"] * similarity + weights["coverage"] * coverage


# Words that appear in many rubric items but say nothing about the specific item.
_GENERIC = frozenset(
    tokenize("team project evidence clear clearly explain explained show shown include item")
)


def item_query(item: dict[str, Any]) -> str:
    return ". ".join(str(item.get(k) or "") for k in ("title", "description", "evidence") if item.get(k))


def item_keywords(item: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    for token in tokenize(item_query(item)):
        if token not in _GENERIC and token not in seen and not token.isdigit():
            seen.append(token)
    return seen


def label_for(signal: float, met_at: float, missing_below: float) -> str:
    if signal >= met_at:
        return "likely_met"
    if signal < missing_below:
        return "likely_missing"
    return "unclear"


def features(
    items: list[dict[str, Any]],
    index: IndexedChunks,
    encoder: Encoder | None = None,
    settings: MLSettings | None = None,
) -> list[dict[str, Any]]:
    """Similarity and coverage for each item (no thresholds applied)."""
    settings = settings or get_ml_settings()
    encoder = encoder or get_encoder()
    doc_tokens = {t for c in index.chunks for t in tokenize(c.text)}
    queries = encoder.encode([item_query(i) for i in items]) if items else np.zeros((0, 1))
    out = []
    for item, qvec in zip(items, queries, strict=True):
        keywords = item_keywords(item)
        found = [k for k in keywords if k in doc_tokens]
        if len(index.chunks):
            sims = index.matrix @ qvec
            best = int(np.argmax(sims))
            cosine = float(sims[best])
        else:
            best, cosine = -1, 0.0
        similarity = rescale(cosine, settings)
        coverage = len(found) / len(keywords) if keywords else 0.0
        out.append(
            {
                "item_id": item.get("id"),
                "cosine": round(cosine, 4),
                "similarity": round(similarity, 4),
                "coverage": round(coverage, 4),
                "signal": round(signal_of(similarity, coverage, settings.prior_signal), 4),
                "variant": settings.prior_signal,
                "weights": signal_weights(settings.prior_signal),
                "best_chunk": best,
                "best_marker": index.chunks[best].label() if best >= 0 else None,
                "keywords_found": found[:8],
                "keywords_missing": [k for k in keywords if k not in doc_tokens][:8],
            }
        )
    return out


def classify(
    items: list[dict[str, Any]], index: IndexedChunks, encoder: Encoder | None = None
) -> list[dict[str, Any]]:
    """Label every checklist item likely_met / unclear / likely_missing without an LLM.

    signal = the ML_PRIOR_SIGNAL variant of (best passage similarity, rescaled) and (share of the item's
    keywords found in the submission); signal >= prior_met_at is likely met, below prior_missing_below likely
    missing.
    """
    settings = get_ml_settings()
    rows = features(items, index, encoder, settings)
    for row in rows:
        row["label"] = label_for(row["signal"], settings.prior_met_at, settings.prior_missing_below)
        row["met_at"], row["missing_below"] = settings.prior_met_at, settings.prior_missing_below
    return rows
