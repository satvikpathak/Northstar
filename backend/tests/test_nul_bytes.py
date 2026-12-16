"""Postgres refuses NUL (0x00) in text values.

A NUL in any JSON or form field (or in text extracted from a PDF) made the write fail and the API answer
500. NULs carry no meaning in text, so they are dropped on the way to the database. The end-to-end part
needs a real Postgres: set TEST_POSTGRES_URL (an empty database).
"""

import os

import pytest
from sqlalchemy import create_engine, text

from app.db import strip_nul_params

PG = os.environ.get("TEST_POSTGRES_URL")


def test_nul_is_removed_from_every_kind_of_parameter_set():
    assert strip_nul_params({"a": "x\x00y", "b": 1, "c": None}) == {"a": "xy", "b": 1, "c": None}
    assert strip_nul_params(("x\x00", 2)) == ("x", 2)
    assert strip_nul_params([{"a": "\x00"}, {"a": "ok"}]) == [{"a": ""}, {"a": "ok"}]
    assert strip_nul_params([("a\x00",), ("b",)]) == [("a",), ("b",)]
    assert strip_nul_params(None) is None


@pytest.mark.skipif(not PG, reason="needs TEST_POSTGRES_URL (an empty Postgres database)")
def test_postgres_engine_accepts_text_with_nul(monkeypatch):
    from app import db

    engine = db._make_engine(PG)
    with engine.begin() as conn:
        conn.execute(text("CREATE TEMP TABLE nul_probe (v text)"))
        conn.execute(text("INSERT INTO nul_probe VALUES (:v)"), {"v": "a\x00b"})
        assert conn.execute(text("SELECT v FROM nul_probe WHERE v = :v"), {"v": "a\x00b"}).scalar() == "ab"
    # Sanity: a plain engine without the hook still fails, so the test would catch a regression.
    plain = create_engine(PG.replace("postgresql://", "postgresql+psycopg://", 1))
    with pytest.raises(Exception, match="NUL"), plain.begin() as conn:
        conn.execute(text("SELECT :v"), {"v": "a\x00b"})
