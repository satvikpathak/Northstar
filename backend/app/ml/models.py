"""Tables owned by the ML layer.

Both carry ``project_id`` as a foreign key to ``project`` with ON DELETE CASCADE, so erasing a project
removes its ML rows even if an indexing job commits after the explicit delete (Postgres enforces it; SQLite
does not enforce foreign keys, so the store also re-checks the owner before it writes).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Column, ForeignKey, Index, Integer, LargeBinary, Text
from sqlmodel import Field, SQLModel

from app.models import utcnow


class Embedding(SQLModel, table=True):
    """One embedding vector per item (chunk_idx 0) or per chunk of a long text (submissions).

    owner_type: dataset | paper | scope | project | submission. ``text_hash`` and ``model`` decide when a
    vector is stale and must be recomputed. ``vector`` holds float32 bytes (dim * 4 bytes).
    """

    __table_args__ = (
        Index("ix_embedding_owner", "owner_type", "owner_id"),
        # One row per chunk of an owner per model: concurrent indexers upsert instead of duplicating.
        Index("uq_embedding_owner_chunk", "owner_type", "owner_id", "chunk_idx", "model", unique=True),
    )

    id: int | None = Field(default=None, primary_key=True)
    owner_type: str
    owner_id: int
    project_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("project.id", ondelete="CASCADE"), index=True, nullable=True),
    )
    chunk_idx: int = 0
    text_hash: str
    model: str
    dim: int
    vector: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    text: str = Field(default="", sa_column=Column(Text))  # the chunk text (submissions) for evidence
    meta: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))  # page, section, ...
    created_at: datetime = Field(default_factory=utcnow)


class MLScore(SQLModel, table=True):
    """The reranker's explanation for one dataset or paper: every component of its hybrid score."""

    __table_args__ = (Index("ix_mlscore_owner", "owner_type", "owner_id", unique=True),)

    id: int | None = Field(default=None, primary_key=True)
    owner_type: str  # dataset | paper
    owner_id: int
    project_id: int = Field(
        sa_column=Column(Integer, ForeignKey("project.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    score: float = 0.0  # 0-1 hybrid score
    components: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    inputs: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))  # e.g. downloads, llm fit
    # Hash of everything the score depends on (project text, candidate set and texts, metadata, weights,
    # model); a read that computes a different one knows the score is stale (app.ml.service.scores_stale).
    fingerprint: str = ""
    updated_at: datetime = Field(default_factory=utcnow)
