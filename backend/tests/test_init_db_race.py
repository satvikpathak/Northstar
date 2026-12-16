"""Two API instances that start together against an empty Postgres must not both try to create the schema.

Cloud Run can start several instances at once (first deploy, or a burst on a fresh Neon branch). Without a
lock both ran CREATE TYPE role ... and the loser exited with UniqueViolation. Needs a real Postgres: set
TEST_POSTGRES_URL (an empty database) to run it.
"""

import multiprocessing
import os

import pytest

PG = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG, reason="needs TEST_POSTGRES_URL (an empty Postgres database)")


def _start(url: str, barrier, results) -> None:
    os.environ["DATABASE_URL"] = url
    from app import db

    barrier.wait()
    try:
        db.init_db()
        results.put("ok")
    except Exception as exc:  # noqa: BLE001 - the test reports whatever went wrong
        results.put(f"{type(exc).__name__}: {str(exc)[:120]}")


def test_parallel_cold_starts_create_the_schema_once():
    from sqlalchemy import create_engine, text

    admin = create_engine(PG.replace("postgresql://", "postgresql+psycopg://", 1))
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    ctx = multiprocessing.get_context("spawn")
    n = 6
    barrier, results = ctx.Barrier(n), ctx.Queue()
    procs = [ctx.Process(target=_start, args=(PG, barrier, results)) for _ in range(n)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
    outcomes = [results.get(timeout=5) for _ in procs]
    assert outcomes == ["ok"] * n
