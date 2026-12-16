"""Embedding store: compute once, persist per item, recompute when the text or the model changes.

Search is exact cosine top-k in numpy over the project's vectors. At this app's scale (tens of items per
project, a few hundred chunks per submission) that is sub-millisecond; see docs/DEPENDENCIES.md for the
limit and the pgvector path.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sqlalchemy import delete
from sqlmodel import Session, col, select

from app.ml import hooks  # noqa: F401  (deletes embeddings with their owner rows)
from app.ml.encoder import Encoder, get_encoder
from app.ml.models import Embedding


@dataclass
class ChunkIn:
    text: str
    meta: dict[str, Any] = field(default_factory=dict)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def to_bytes(vector: np.ndarray) -> bytes:
    return np.asarray(vector, dtype=np.float32).tobytes()


def from_bytes(data: bytes) -> np.ndarray:
    return np.frombuffer(data, dtype=np.float32)


def rows_for(session: Session, owner_type: str, owner_ids: list[int]) -> list[Embedding]:
    """Stored embedding rows of these owners, in owner then chunk order."""
    if not owner_ids:
        return []
    return list(
        session.exec(
            select(Embedding)
            .where(Embedding.owner_type == owner_type, col(Embedding.owner_id).in_(owner_ids))
            .order_by(col(Embedding.owner_id), col(Embedding.chunk_idx))
        )
    )


def ensure_chunks(
    session: Session,
    owner_type: str,
    owner_id: int,
    project_id: int | None,
    chunks: list[ChunkIn],
    encoder: Encoder | None = None,
) -> list[Embedding]:
    """Return the owner's embedding rows, (re)computing them if any chunk text or the model changed.

    Adds to the session and flushes; the caller commits.
    """
    encoder = encoder or get_encoder()
    existing = rows_for(session, owner_type, [owner_id])
    wanted = [text_hash(c.text) for c in chunks]
    if (
        len(existing) == len(chunks)
        and all(r.model == encoder.name for r in existing)
        and [r.text_hash for r in existing] == wanted
    ):
        return existing
    if existing:
        session.exec(
            delete(Embedding).where(
                col(Embedding.owner_type) == owner_type, col(Embedding.owner_id) == owner_id
            )
        )
    vectors = encoder.encode([c.text for c in chunks])
    rows = [
        Embedding(
            owner_type=owner_type,
            owner_id=owner_id,
            project_id=project_id,
            chunk_idx=i,
            text_hash=wanted[i],
            model=encoder.name,
            dim=int(vectors.shape[1]),
            vector=to_bytes(vectors[i]),
            text=chunk.text if owner_type == "submission" else "",
            meta=chunk.meta,
        )
        for i, chunk in enumerate(chunks)
    ]
    session.add_all(rows)
    session.flush()
    return rows


def ensure_items(
    session: Session,
    owner_type: str,
    items: list[tuple[int, str]],
    project_id: int | None,
    encoder: Encoder | None = None,
) -> dict[int, np.ndarray]:
    """Single-vector items (datasets, papers, projects): returns {owner_id: vector}, encoding only the
    stale or missing ones in one batch."""
    encoder = encoder or get_encoder()
    ids = [owner_id for owner_id, _ in items]
    current = {r.owner_id: r for r in rows_for(session, owner_type, ids) if r.chunk_idx == 0}
    stale = [
        (owner_id, text)
        for owner_id, text in items
        if owner_id not in current
        or current[owner_id].text_hash != text_hash(text)
        or current[owner_id].model != encoder.name
    ]
    if stale:
        stale_ids = [owner_id for owner_id, _ in stale]
        session.exec(
            delete(Embedding).where(
                col(Embedding.owner_type) == owner_type, col(Embedding.owner_id).in_(stale_ids)
            )
        )
        vectors = encoder.encode([text for _, text in stale])
        for (owner_id, text), vector in zip(stale, vectors, strict=True):
            row = Embedding(
                owner_type=owner_type,
                owner_id=owner_id,
                project_id=project_id,
                text_hash=text_hash(text),
                model=encoder.name,
                dim=int(vector.shape[0]),
                vector=to_bytes(vector),
            )
            session.add(row)
            current[owner_id] = row
        session.flush()
    return {owner_id: from_bytes(current[owner_id].vector) for owner_id in ids}


def cosine_top_k(query: np.ndarray, matrix: np.ndarray, k: int) -> list[tuple[int, float]]:
    """Indices and cosine similarities of the k best rows (vectors are unit length)."""
    if matrix.size == 0 or k <= 0:
        return []
    sims = matrix @ query
    k = min(k, len(sims))
    top = np.argpartition(-sims, k - 1)[:k]
    top = top[np.argsort(-sims[top], kind="stable")]
    return [(int(i), float(sims[i])) for i in top]


def delete_for_owner(session: Session, owner_type: str, owner_id: int) -> None:
    session.exec(
        delete(Embedding).where(col(Embedding.owner_type) == owner_type, col(Embedding.owner_id) == owner_id)
    )
