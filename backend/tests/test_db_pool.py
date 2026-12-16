"""DB_POOL_SIZE=0 turns the connection pool off, so no idle connection stays open to the database.

Neon's free compute scales to zero after 5 idle minutes and the free plan has 100 compute-hours a month (a
compute that never sleeps uses about 186). If idle pooled connections ever keep it awake, DB_POOL_SIZE=0
closes every connection when its request ends."""

from sqlalchemy.pool import NullPool, QueuePool

from app import db

URL = "postgresql://u:p@ep-x-pooler.ap-southeast-1.aws.neon.tech/db?sslmode=require"


def test_default_keeps_a_small_pool(monkeypatch):
    monkeypatch.setattr(db._settings, "db_pool_size", 3)
    assert isinstance(db._make_engine(URL).pool, QueuePool)


def test_zero_means_no_pool(monkeypatch):
    monkeypatch.setattr(db._settings, "db_pool_size", 0)
    engine = db._make_engine(URL)
    assert isinstance(engine.pool, NullPool)
    assert engine.dialect.name == "postgresql"
