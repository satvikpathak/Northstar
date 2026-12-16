"""API instances that start together against an empty Postgres must not all create the schema and seeds.

Cloud Run can start several instances at once (first deploy, or a burst on a fresh Neon branch). Without a
lock both ran CREATE TYPE role ... (then INSERT the default checklist) and the loser exited with
UniqueViolation. Needs a real Postgres: set TEST_POSTGRES_URL (an empty database) to run it.
"""

import multiprocessing
import os

import pytest

PG = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG, reason="needs TEST_POSTGRES_URL (an empty Postgres database)")


def _start(url: str, barrier, results) -> None:
    os.environ["DATABASE_URL"] = url
    from app.config import get_settings
    from app.main import bootstrap_database

    barrier.wait()
    try:
        bootstrap_database(get_settings())
        results.put("ok")
    except Exception as exc:  # noqa: BLE001 - the test reports whatever went wrong
        results.put(f"{type(exc).__name__}: {str(exc)[:120]}")


def test_parallel_cold_starts_prepare_the_database_once():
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
