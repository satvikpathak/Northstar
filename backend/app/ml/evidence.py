"""Semantic evidence retrieval over a submission's chunks (hybrid: embeddings + BM25).

Called by: app.agents.tools.evidence (find_evidence), app.ml.refresh (indexing), app.ml.prior.
Calls: app.ml.chunking, app.ml.encoder, app.ml.bm25, app.ml.store, app.ml.settings.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from sqlmodel import Session

from app.ml.bm25 import BM25, normalise
from app.ml.chunking import Chunk, chunk_text
from app.ml.encoder import Encoder, get_encoder, token_counter
from app.ml.settings import get_ml_settings
from app.ml.store import ChunkIn, ensure_chunks, from_bytes
from app.ml.text import tokenize
from app.models import Submission


@dataclass
class IndexedChunks:
    chunks: list[Chunk]
    matrix: np.ndarray  # (n, dim) unit vectors
    bm25: BM25


def build_index(chunks: list[Chunk], matrix: np.ndarray) -> IndexedChunks:
    settings = get_ml_settings()
    bm25 = BM25([tokenize(c.text) for c in chunks], k1=settings.bm25_k1, b=settings.bm25_b)
    return IndexedChunks(chunks, matrix, bm25)


def index_submission(
    session: Session, submission: Submission, encoder: Encoder | None = None
) -> IndexedChunks:
    """Chunk and embed the submission text (cached in the embedding table until the text changes)."""
    settings = get_ml_settings()
    encoder = encoder or get_encoder()
    chunks = chunk_text(
        submission.text or "",
        settings.chunk_words,
        settings.chunk_overlap_words,
        count_tokens=token_counter(encoder),
        max_tokens=settings.chunk_max_tokens,
    )
    rows = ensure_chunks(
        session,
        "submission",
        submission.id,
        submission.project_id,
        [
            ChunkIn(
                c.text,
                {
                    "page_start": c.page_start,
                    "page_end": c.page_end,
                    "section": c.section,
                    "start": c.start_word,
                },
            )
            for c in chunks
        ],
        encoder,
    )
    session.commit()
    dim = rows[0].dim if rows else 384
    matrix = np.vstack([from_bytes(r.vector) for r in rows]) if rows else np.zeros((0, dim), np.float32)
    return build_index(chunks, matrix)


def search(
    index: IndexedChunks,
    query: str,
    top_k: int | None = None,
    encoder: Encoder | None = None,
    w_semantic: float | None = None,
    min_score: float | None = None,
) -> list[dict[str, Any]]:
    """Best chunks for ``query``.

    Each chunk gets score = w x cosine(query, chunk) + (1 - w) x BM25, where BM25 is divided by the best BM25
    score in this submission so both parts lie in [0, 1]. Chunks are sorted by score; the first ``top_k``
    with score >= ``min_score`` are returned. Unset arguments come from the ML settings in app/config.py.
    """
    if not index.chunks:
        return []
    settings = get_ml_settings()
    top_k = settings.evidence_top_k if top_k is None else top_k
    min_score = settings.evidence_min_score if min_score is None else min_score
    encoder = encoder or get_encoder()
    w = settings.evidence_w_semantic if w_semantic is None else w_semantic
    sims = index.matrix @ encoder.encode([query])[0] if w > 0 else np.zeros(len(index.chunks))
    # BM25 is unbounded; dividing by the best score puts it in [0, 1] so it can be mixed with the cosine.
    lexical = normalise(index.bm25.scores(tokenize(query))) if w < 1 else [0.0] * len(index.chunks)
    scores = [w * float(sims[i]) + (1 - w) * lexical[i] for i in range(len(index.chunks))]
    ranked = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
    order = [i for i in ranked if scores[i] >= min_score][: max(top_k, 0)]
    return [
        {
            "rank": n + 1,
            "chunk": i,
            "marker": index.chunks[i].label(),
            "page_start": index.chunks[i].page_start,
            "page_end": index.chunks[i].page_end,
            "section": index.chunks[i].section,
            "score": round(scores[i], 4),
            "cosine": round(float(sims[i]), 4),
            "bm25": round(lexical[i], 4),
            "text": index.chunks[i].text,
        }
        for n, i in enumerate(order)
    ]
