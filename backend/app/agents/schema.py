"""Small in-place schema upgrades for lane B columns added after a database was first created.

``init_db`` only runs ``create_all``, which never adds a column to an existing table. Each upgrade here is
idempotent and runs at startup right after ``init_db``.
"""

from __future__ import annotations

import logging

from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import DBAPIError

log = logging.getLogger(__name__)

# table -> [(column, DDL type with default)]
ADDED_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "agentrun": [("cache_write_tokens", "INTEGER NOT NULL DEFAULT 0"), ("user_id", "INTEGER")],
    "paper": [("abstract", "TEXT NOT NULL DEFAULT ''")],
    "chatmessage": [("synthetic", "BOOLEAN NOT NULL DEFAULT FALSE")],
    "model_call_ledger": [("own_key", "BOOLEAN NOT NULL DEFAULT FALSE")],
}

# Server-written chat notices from before ``chatmessage.synthetic`` existed: every one starts with this text.
OLD_NOTICE_PREFIX = "Sorry, I could not answer this time ("

# (index name as SQLModel names it, table, column): indexes the model declares on added columns
ADDED_INDEXES: list[tuple[str, str, str]] = [("ix_agentrun_user_id", "agentrun", "user_id")]


def upgrade_agent_tables(engine: Engine) -> list[str]:
    """Add any missing lane B columns. Returns the "table.column" names that were added."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    added: list[str] = []
    for table, columns in ADDED_COLUMNS.items():
        if table not in tables:
            continue
        present = {c["name"] for c in inspector.get_columns(table)}
        for name, ddl in columns:
            if name in present:
                continue
            try:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
            except DBAPIError:
                # another replica starting at the same moment may have added it first
                refreshed = {c["name"] for c in inspect(engine).get_columns(table)}
                if name not in refreshed:
                    raise
                continue
            added.append(f"{table}.{name}")
            log.info("Added column %s.%s", table, name)
    if "chatmessage" in tables:
        _mark_old_notices(engine, tables)
    for index, table, column in ADDED_INDEXES:
        if table in tables:
            # IF NOT EXISTS works on SQLite and Postgres and makes a restart idempotent (one API process).
            with engine.begin() as conn:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS {index} ON {table} ({column})"))
    return added


def _mark_old_notices(engine: Engine, tables: set[str]) -> None:
    """Every start, idempotent: flag the notices the server wrote before ``chatmessage.synthetic`` existed
    (or before this step ran on a database that already had the column), so they stay out of the model's
    history like new ones. A notice is an assistant row with the old notice text, or one attached to a run
    that ended without an answer. Rows already marked are not touched."""
    columns = {c["name"] for c in inspect(engine).get_columns("chatmessage")}
    if "synthetic" not in columns:
        return
    conditions = ["content LIKE :prefix"]
    if "agentrun" in tables and "run_id" in columns:
        conditions.append(
            # A run without an answer: its chat row can only be a notice. A failed or refused run that kept a
            # partial answer stored the model's own text, so it is not matched.
            "run_id IN (SELECT id FROM agentrun WHERE final_text IS NULL OR final_text = '')"
        )
    with engine.begin() as conn:
        marked = conn.execute(
            text(
                "UPDATE chatmessage SET synthetic = TRUE "
                f"WHERE synthetic = FALSE AND role = 'assistant' AND ({' OR '.join(conditions)})"
            ),
            {"prefix": OLD_NOTICE_PREFIX + "%"},
        ).rowcount
    if marked:
        log.info("Marked %s earlier server notice(s) in chatmessage as synthetic", marked)
