"""Database engine and session dependency."""

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

_settings = get_settings()


def _make_engine(url: str):
    if url.startswith("sqlite"):
        db_file = url.split("///", 1)[-1]
        if db_file and db_file != ":memory:":
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)
        if db_file == ":memory:" or url.endswith(":memory:"):
            return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
        return create_engine(url, connect_args={"check_same_thread": False})
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    # Neon: the pooled endpoint (host contains "-pooler") runs PgBouncer in transaction mode, where server-
    # side prepared statements are not safe, so psycopg must not prepare. connect_timeout covers a cold Neon
    # compute (it wakes in about a second). pool_recycle drops connections before Neon closes idle ones.
    connect_args: dict = {"connect_timeout": 15}
    if "-pooler." in url:
        connect_args["prepare_threshold"] = None
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=_settings.db_pool_size,
        max_overflow=_settings.db_max_overflow,
        pool_recycle=_settings.db_pool_recycle_s,
        pool_timeout=10,
        connect_args=connect_args,
    )


engine = _make_engine(_settings.database_url)


# Any fixed number: every instance asks Postgres for the same lock while it creates the schema.
_SCHEMA_LOCK_KEY = 7_201_812_026


def init_db() -> None:
    from app import models  # noqa: F401  (register tables)

    if engine.dialect.name != "postgresql":
        SQLModel.metadata.create_all(engine)
        return
    # Several Cloud Run instances can start at the same moment against an empty database; without a lock
    # they all run CREATE TYPE/TABLE and all but one crash. A transaction-scoped advisory lock serialises
    # them (and works through Neon's PgBouncer in transaction mode, unlike a session lock). Postgres DDL is
    # transactional, so the schema appears all at once when the first instance commits; the others then find
    # it and create nothing.
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _SCHEMA_LOCK_KEY})
        SQLModel.metadata.create_all(conn)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
