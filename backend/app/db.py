"""Database engine and session dependency."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import event, text
from sqlalchemy.pool import NullPool, StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

_settings = get_settings()


def _clean(value):
    return value.replace("\x00", "") if isinstance(value, str) else value


def strip_nul_params(params):
    """Drop NUL characters from string parameters (dict, tuple, or a list of either for executemany).

    Postgres refuses NUL in text, so one stray NUL in a form field or a PDF's extracted text used to fail the
    whole request with a 500. NUL has no meaning in text; removing it is the same as what users see.
    """
    if isinstance(params, dict):
        return {k: _clean(v) for k, v in params.items()}
    if isinstance(params, tuple):
        return tuple(_clean(v) for v in params)
    if isinstance(params, list):
        return [strip_nul_params(p) for p in params]
    return params


def _strip_nul_before_execute(conn, cursor, statement, parameters, context, executemany):
    return statement, strip_nul_params(parameters)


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
    if _settings.db_pool_size <= 0:
        # No pool: each session opens its own connection and closes it at the end, so nothing idle stays
        # connected (the fallback if pooled connections keep Neon's free compute from scaling to zero).
        pg_engine = create_engine(url, poolclass=NullPool, connect_args=connect_args)
    else:
        pg_engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_size=_settings.db_pool_size,
            max_overflow=_settings.db_max_overflow,
            pool_recycle=_settings.db_pool_recycle_s,
            pool_timeout=10,
            connect_args=connect_args,
        )
    event.listen(pg_engine, "before_cursor_execute", _strip_nul_before_execute, retval=True)
    return pg_engine


engine = _make_engine(_settings.database_url)


# Any fixed number: every instance asks Postgres for the same lock while it prepares the database.
_STARTUP_LOCK_KEY = 7_201_812_026


def init_db() -> None:
    from app import models  # noqa: F401  (register tables)

    SQLModel.metadata.create_all(engine)


@contextmanager
def startup_lock() -> Iterator[None]:
    """Hold a database-wide lock while one instance creates the schema and seeds.

    Several API instances can start at the same moment against an empty database; without a lock they
    all run CREATE TYPE/TABLE and INSERT the seed rows, and all but one crash. The lock is a transaction-
    scoped advisory lock on a connection of its own, kept open until the block ends: that also works through
    Neon's PgBouncer in transaction mode (an open transaction keeps its server connection), unlike a session
    lock. The other instances wait, then find everything in place and create nothing.
    """
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as conn, conn.begin():
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _STARTUP_LOCK_KEY})
        yield


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
