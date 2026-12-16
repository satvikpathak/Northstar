"""Embedding store: compute once, persist per item, recompute when the text or the model changes.

Search is exact cosine top-k in numpy over the project's vectors. At this app's scale (tens of items per
project, a few hundred chunks per submission) that is sub-millisecond; see docs/DEPENDENCIES.md for the
limit and the pgvector path.

Writes are safe against two races:
- erasure: encoding takes time, and the project or the owner row may be deleted meanwhile. Before writing,
  the store locks the project row and the owner row (``FOR KEY SHARE`` on Postgres: a concurrent DELETE of
  either waits for this transaction, and its ON DELETE CASCADE or delete hook then removes what was written)
  and checks that both still exist; if not, nothing is written. SQLite has no row locks, so after writing
  (which takes SQLite's single write lock, so no delete can commit until this transaction ends) the store
  checks again and removes its own rows if the owner is gone.
- concurrent indexing of the same owner: rows are upserted on the unique key
  (owner_type, owner_id, chunk_idx, model), so two writers never leave duplicate rows.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sqlalchemy import delete, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, col, select

from app.ml import hooks  # noqa: F401  (deletes embeddings with their owner rows)
from app.ml.encoder import Encoder, get_encoder
from app.ml.models import Embedding
from app.models import DatasetCandidate, Paper, Project, ScopeVersion, Submission, utcnow

OWNER_MODELS: dict[str, type] = {
    "dataset": DatasetCandidate,
    "paper": Paper,
    "submission": Submission,
    "scope": ScopeVersion,
    "project": Project,
}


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


def rows_for(
    session: Session, owner_type: str, owner_ids: list[int], model: str | None = None
) -> list[Embedding]:
    """Stored embedding rows of these owners (of one model if given), in owner then chunk order."""
    if not owner_ids:
        return []
    query = select(Embedding).where(
        Embedding.owner_type == owner_type, col(Embedding.owner_id).in_(owner_ids)
    )
    if model is not None:
        query = query.where(Embedding.model == model)
    return list(
        session.exec(
            query.order_by(col(Embedding.owner_id), col(Embedding.chunk_idx)).execution_options(
                populate_existing=True
            )
        )
    )


def lock_project(session: Session, project_id: int | None) -> bool:
    """Lock the project row against deletion until this transaction ends; False if it no longer exists.

    ``FOR KEY SHARE`` on Postgres (other readers and updates go on; only a DELETE waits). SQLite ignores the
    lock; there callers re-check after writing (see ``_write_owner``).
    """
    if project_id is None:
        return True
    query = select(Project.id).where(Project.id == project_id).with_for_update(read=True, key_share=True)
    return session.exec(query).first() is not None


def owner_alive(session: Session, owner_type: str, owner_id: int, project_id: int | None) -> bool:
    """Lock the project and the owner row against deletion (Postgres), then check both still exist.

    Locks are taken project first, then owner, before any embedding row is written: the same order as the
    deletes (owner row, then its embeddings), so the two never wait on each other in a cycle.
    """
    if not lock_project(session, project_id):
        return False
    model = OWNER_MODELS.get(owner_type)
    if model is None:
        return True
    query = select(model.id).where(model.id == owner_id).with_for_update(read=True, key_share=True)
    if project_id is not None and model is not Project:
        query = query.where(model.project_id == project_id)
    return session.exec(query).first() is not None


def _upsert(session: Session, values: list[dict[str, Any]]) -> None:
    """Insert rows, or overwrite the row with the same (owner_type, owner_id, chunk_idx, model)."""
    if not values:
        return
    dialect = session.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    stmt = insert(Embedding).values(values)
    updated = ("project_id", "text_hash", "dim", "vector", "text", "meta", "created_at")
    stmt = stmt.on_conflict_do_update(
        index_elements=["owner_type", "owner_id", "chunk_idx", "model"],
        set_={name: stmt.excluded[name] for name in updated},
    )
    session.exec(stmt)


def _write_owner(
    session: Session,
    owner_type: str,
    owner_id: int,
    project_id: int | None,
    model: str,
    values: list[dict[str, Any]],
    replace_all: bool,
) -> bool:
    """Write one owner's rows if the owner is still alive. ``replace_all`` drops chunks beyond the new ones
    (a shorter text) and rows of other models. Returns False when nothing was written."""
    if not owner_alive(session, owner_type, owner_id, project_id):
        return False
    owner = (col(Embedding.owner_type) == owner_type, col(Embedding.owner_id) == owner_id)
    if replace_all:
        session.exec(
            delete(Embedding).where(
                *owner, or_(col(Embedding.model) != model, col(Embedding.chunk_idx) >= len(values))
            )
        )
    _upsert(session, values)
    if session.get_bind().dialect.name != "postgresql" and not owner_alive(
        session, owner_type, owner_id, project_id
    ):
        # SQLite: a delete committed between the check and the write; this transaction now holds the write
        # lock, so removing the rows here cannot race with it.
        delete_for_owner(session, owner_type, owner_id)
        return False
    return True


def _row_values(
    owner_type: str, owner_id: int, project_id: int | None, idx: int, model: str, vector: np.ndarray, **extra
) -> dict[str, Any]:
    return {
        "owner_type": owner_type,
        "owner_id": owner_id,
        "project_id": project_id,
        "chunk_idx": idx,
        "model": model,
        "dim": int(vector.shape[0]),
        "vector": to_bytes(vector),
        "text": extra.get("text", ""),
        "meta": extra.get("meta", {}),
        "text_hash": extra["text_hash"],
        "created_at": utcnow(),
    }


def ensure_chunks(
    session: Session,
    owner_type: str,
    owner_id: int,
    project_id: int | None,
    chunks: list[ChunkIn],
    encoder: Encoder | None = None,
) -> list[Embedding]:
    """Return the owner's embedding rows, (re)computing them if any chunk text or the model changed.

    Writes in the session (the caller commits). If the owner or its project was deleted while encoding,
    nothing is written and unsaved rows are returned so the caller can still finish its read-only work.
    """
    encoder = encoder or get_encoder()
    existing = rows_for(session, owner_type, [owner_id], encoder.name)
    wanted = [text_hash(c.text) for c in chunks]
    if len(existing) == len(chunks) and [r.text_hash for r in existing] == wanted:
        return existing
    vectors = encoder.encode([c.text for c in chunks])  # slow part: no write lock is held while it runs
    values = [
        _row_values(
            owner_type,
            owner_id,
            project_id,
            i,
            encoder.name,
            vectors[i],
            text_hash=wanted[i],
            text=chunk.text if owner_type == "submission" else "",
            meta=chunk.meta,
        )
        for i, chunk in enumerate(chunks)
    ]
    if _write_owner(session, owner_type, owner_id, project_id, encoder.name, values, replace_all=True):
        session.flush()
        return rows_for(session, owner_type, [owner_id], encoder.name)
    return [Embedding(**v) for v in values]


def ensure_items(
    session: Session,
    owner_type: str,
    items: list[tuple[int, str]],
    project_id: int | None,
    encoder: Encoder | None = None,
) -> dict[int, np.ndarray]:
    """Single-vector items (datasets, papers, projects): returns {owner_id: vector}, encoding only the
    stale or missing ones in one batch. Writes in the session (the caller commits)."""
    encoder = encoder or get_encoder()
    vectors, stale = stored_vectors(session, owner_type, items, encoder.name)
    if stale:
        fresh = encoder.encode([text for _, text in stale])
        for (owner_id, text), vector in zip(stale, fresh, strict=True):
            vectors[owner_id] = vector
            values = [
                _row_values(
                    owner_type, owner_id, project_id, 0, encoder.name, vector, text_hash=text_hash(text)
                )
            ]
            _write_owner(session, owner_type, owner_id, project_id, encoder.name, values, replace_all=True)
        session.flush()
    return {owner_id: vectors[owner_id] for owner_id, _ in items}


def stored_vectors(
    session: Session, owner_type: str, items: list[tuple[int, str]], model: str
) -> tuple[dict[int, np.ndarray], list[tuple[int, str]]]:
    """Read-only: stored up-to-date vectors of these items, and the (id, text) of missing or stale ones."""
    current = {
        r.owner_id: r for r in rows_for(session, owner_type, [i for i, _ in items], model) if r.chunk_idx == 0
    }
    vectors: dict[int, np.ndarray] = {}
    stale: list[tuple[int, str]] = []
    for owner_id, text in items:
        row = current.get(owner_id)
        if row is not None and row.text_hash == text_hash(text):
            vectors[owner_id] = from_bytes(row.vector)
        else:
            stale.append((owner_id, text))
    return vectors, stale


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
