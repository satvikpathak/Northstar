"""Small in-place schema upgrades for lane B columns added after a database was first created.

``init_db`` only runs ``create_all``, which never adds a column to an existing table. Each upgrade here is
idempotent and runs at startup right after ``init_db``.
"""

from __future__ import annotations

import logging

from sqlalchemy import Connection, Engine, inspect, text
from sqlalchemy.exc import DBAPIError

log = logging.getLogger(__name__)

# table -> [(column, DDL type with default)]
ADDED_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "agentrun": [("cache_write_tokens", "INTEGER NOT NULL DEFAULT 0"), ("user_id", "INTEGER")],
    "chatmessage": [("synthetic", "BOOLEAN NOT NULL DEFAULT FALSE")],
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
                    if conn.dialect.name == "sqlite":
                        # The sqlite3 driver opens no transaction before DDL; open one so the column and the
                        # notice marking below commit together (Postgres DDL is transactional already).
                        conn.exec_driver_sql("BEGIN")
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    if (table, name) == ("chatmessage", "synthetic"):
                        # Same transaction as the column: a crash in between leaves neither, so the next
                        # start adds the column and marks the old notices then.
                        _mark_old_notices(conn, tables, "run_id" in present)
            except DBAPIError:
                # another replica starting at the same moment may have added it first
                refreshed = {c["name"] for c in inspect(engine).get_columns(table)}
                if name not in refreshed:
                    raise
                continue
            added.append(f"{table}.{name}")
            log.info("Added column %s.%s", table, name)
    for index, table, column in ADDED_INDEXES:
        if table in tables:
            # IF NOT EXISTS works on SQLite and Postgres and makes a restart idempotent (one API process).
            with engine.begin() as conn:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS {index} ON {table} ({column})"))
    return added


def _mark_old_notices(conn: Connection, tables: set[str], has_run_id: bool) -> None:
    """Once, when the marker column is added: flag the notices the server wrote before it existed, so they
    stay out of the model's history like new ones. A notice is an assistant row with the old notice text, or
    one attached to a run that failed, was refused or ended without an answer."""
    conditions = ["content LIKE :prefix"]
    if "agentrun" in tables and has_run_id:
        conditions.append(
            "run_id IN (SELECT id FROM agentrun WHERE status IN ('failed', 'refused') "
            "OR final_text IS NULL OR final_text = '')"
        )
    marked = conn.execute(
        text(
            "UPDATE chatmessage SET synthetic = TRUE "
            f"WHERE role = 'assistant' AND ({' OR '.join(conditions)})"
        ),
        {"prefix": OLD_NOTICE_PREFIX + "%"},
    ).rowcount
    if marked:
        log.info("Marked %s earlier server notice(s) in chatmessage as synthetic", marked)
