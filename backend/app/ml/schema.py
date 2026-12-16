"""In-place upgrades for ML tables created before their constraints existed (``create_all`` never alters).

Idempotent; runs at startup after ``init_db``:
- removes duplicate embedding rows (keeps the newest per owner/chunk/model) and creates the unique index;
- on Postgres, deletes ML rows whose project no longer exists and adds the ``project_id`` foreign keys with
  ON DELETE CASCADE. SQLite cannot add a constraint to an existing table; a SQLite database created before
  this change keeps working (the store's owner re-check covers erasure there) and gets the constraint when
  the table is recreated.
"""

from __future__ import annotations

import logging

from sqlalchemy import Engine, inspect, text

log = logging.getLogger(__name__)

UNIQUE_INDEX = "uq_embedding_owner_chunk"
FOREIGN_KEYS = {"embedding": "fk_embedding_project_id", "mlscore": "fk_mlscore_project_id"}


def upgrade_ml_tables(engine: Engine) -> list[str]:
    """Apply the missing ML constraints. Returns a description of each change made."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    done: list[str] = []
    if "mlscore" in tables and "fingerprint" not in {c["name"] for c in inspector.get_columns("mlscore")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE mlscore ADD COLUMN fingerprint VARCHAR NOT NULL DEFAULT ''"))
        done.append("mlscore: fingerprint column")
    if "embedding" in tables and UNIQUE_INDEX not in {
        ix["name"] for ix in inspector.get_indexes("embedding")
    }:
        with engine.begin() as conn:
            removed = conn.execute(
                text(
                    "DELETE FROM embedding WHERE id NOT IN (SELECT MAX(id) FROM embedding "
                    "GROUP BY owner_type, owner_id, chunk_idx, model)"
                )
            ).rowcount
            conn.execute(
                text(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {UNIQUE_INDEX} "
                    "ON embedding (owner_type, owner_id, chunk_idx, model)"
                )
            )
        done.append(f"embedding: unique index ({removed} duplicate rows removed)")
    if engine.dialect.name != "postgresql":
        return done
    for table, name in FOREIGN_KEYS.items():
        if table not in tables:
            continue
        if any(fk["referred_table"] == "project" for fk in inspector.get_foreign_keys(table)):
            continue
        with engine.begin() as conn:
            orphans = conn.execute(
                text(
                    f"DELETE FROM {table} WHERE project_id IS NOT NULL "
                    "AND project_id NOT IN (SELECT id FROM project)"
                )
            ).rowcount
            conn.execute(
                text(
                    f"ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY (project_id) "
                    "REFERENCES project (id) ON DELETE CASCADE"
                )
            )
        done.append(f"{table}: project_id foreign key ({orphans} orphan rows removed)")
    for change in done:
        log.info("ML schema upgrade: %s", change)
    return done
