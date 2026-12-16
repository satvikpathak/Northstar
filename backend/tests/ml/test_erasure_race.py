"""Indexing must never leave ML rows behind for a project (or owner) that was erased while it ran, and two
indexers racing on the same owner must not duplicate rows."""

import pytest
from sqlalchemy import func, inspect
from sqlmodel import Session, select

from app.api.projects import delete_project_rows
from app.db import engine
from app.ml.encoder import HashEncoder
from app.ml.evidence import index_submission
from app.ml.models import Embedding
from app.ml.store import ChunkIn, ensure_chunks
from app.models import Project, Submission

TEXT = "[page 1]\nMethod\nWe fine-tune a small transformer on movie reviews and compare it with a baseline.\n"


class SideEffectEncoder(HashEncoder):
    """Runs ``during`` once, in the middle of the first encode call (while the model would be working)."""

    def __init__(self, during):
        super().__init__()
        self.during = during

    def encode(self, texts):
        if self.during is not None:
            during, self.during = self.during, None
            during()
        return super().encode(texts)


def _submission(session, project) -> Submission:
    sub = Submission(project_id=project.id, kind="text", stage="proposal", title="Report", text=TEXT)
    session.add(sub)
    session.commit()
    session.refresh(sub)
    return sub


def _count(model=Embedding) -> int:
    with Session(engine) as db:
        return db.exec(select(func.count()).select_from(model)).one()


def test_project_erased_while_indexing_leaves_no_embeddings(session, project):
    sub = _submission(session, project)
    pid = project.id

    def erase() -> None:  # another request deletes the project while the model encodes
        with Session(engine) as other:
            delete_project_rows(other, other.get(Project, pid))
            other.commit()

    index_submission(session, sub, SideEffectEncoder(erase))
    assert _count() == 0


def test_submission_deleted_while_indexing_leaves_no_embeddings(session, project):
    sub = _submission(session, project)
    sid = sub.id

    def delete_submission() -> None:
        with Session(engine) as other:
            other.delete(other.get(Submission, sid))
            other.commit()

    index_submission(session, sub, SideEffectEncoder(delete_submission))
    assert _count() == 0


def test_racing_indexers_do_not_duplicate_rows(session, project):
    sub = _submission(session, project)
    chunks = [ChunkIn("first passage"), ChunkIn("second passage")]

    def other_indexer() -> None:  # a second request indexes the same submission and commits first
        with Session(engine) as other:
            ensure_chunks(other, "submission", sub.id, project.id, chunks, HashEncoder())
            other.commit()

    ensure_chunks(session, "submission", sub.id, project.id, chunks, SideEffectEncoder(other_indexer))
    session.commit()
    assert _count() == 2


def test_ml_tables_reference_the_project_and_embeddings_are_unique_per_chunk():
    insp = inspect(engine)
    for table in ("embedding", "mlscore"):
        fks = insp.get_foreign_keys(table)
        assert any(
            fk["referred_table"] == "project" and fk["constrained_columns"] == ["project_id"] for fk in fks
        )
        assert all(
            fk["options"].get("ondelete") == "CASCADE" for fk in fks if fk["referred_table"] == "project"
        )
    unique = [ix for ix in insp.get_indexes("embedding") if ix["unique"]]
    assert any(ix["column_names"] == ["owner_type", "owner_id", "chunk_idx", "model"] for ix in unique)


def test_upgrade_removes_duplicates_and_adds_the_unique_index(session, project):
    from sqlalchemy import text

    from app.ml.schema import UNIQUE_INDEX, upgrade_ml_tables

    with engine.begin() as conn:  # a database from before the constraint, with a duplicated chunk
        conn.execute(text(f"DROP INDEX {UNIQUE_INDEX}"))
        for _ in range(2):
            conn.execute(
                text(
                    "INSERT INTO embedding (owner_type, owner_id, project_id, chunk_idx, text_hash, model, "
                    "dim, vector, text, meta, created_at) VALUES ('project', :p, :p, 0, 'h', 'm', 1, :v, '', "
                    "'{}', '2026-01-01')"
                ),
                {"p": project.id, "v": b"\x00"},
            )
    assert upgrade_ml_tables(engine) == ["embedding: unique index (1 duplicate rows removed)"]
    assert upgrade_ml_tables(engine) == []
    assert _count() == 1


postgres_only = pytest.mark.skipif(
    engine.dialect.name != "postgresql", reason="needs Postgres (foreign keys)"
)


@postgres_only
def test_project_delete_waits_for_an_indexer_and_cascades(session, project):
    """An indexer that locked the project commits first; the delete then cascades to what it wrote."""
    import threading

    pid = project.id
    session.rollback()
    locked, release = threading.Event(), threading.Event()

    def indexer() -> None:
        with Session(engine) as db:
            sub = Submission(project_id=pid, kind="text", title="r", text="x")
            db.add(sub)
            db.commit()
            assert ensure_chunks(db, "submission", sub.id, pid, [ChunkIn("x")], HashEncoder())
            locked.set()
            release.wait(5)
            db.commit()

    worker = threading.Thread(target=indexer)
    worker.start()
    assert locked.wait(5)
    deleter_done = threading.Event()

    def deleter() -> None:
        with Session(engine) as db:
            delete_project_rows(db, db.get(Project, pid))
            db.commit()
        deleter_done.set()

    threading.Thread(target=deleter).start()
    assert not deleter_done.wait(0.5)  # blocked by the indexer's lock on the project row
    release.set()
    worker.join(5)
    assert deleter_done.wait(5)
    assert _count() == 0


@postgres_only
def test_upgrade_adds_the_project_foreign_keys_on_postgres(session, project):
    from sqlalchemy import text

    from app.ml.schema import upgrade_ml_tables

    session.rollback()  # end the fixture's read transaction so ALTER TABLE can take its lock

    with engine.begin() as conn:  # a database from before the constraint, with an orphan row
        for table in ("embedding", "mlscore"):
            for fk in inspect(engine).get_foreign_keys(table):
                conn.execute(text(f'ALTER TABLE {table} DROP CONSTRAINT "{fk["name"]}"'))
        conn.execute(
            text(
                "INSERT INTO embedding (owner_type, owner_id, project_id, chunk_idx, text_hash, model, dim, "
                "vector, text, meta, created_at) VALUES ('project', 1, 424242, 0, 'h', 'm', 1, :v, '', '{}', "
                "'2026-01-01')"
            ),
            {"v": b"\x00"},
        )
    assert upgrade_ml_tables(engine) == [
        "embedding: project_id foreign key (1 orphan rows removed)",
        "mlscore: project_id foreign key (0 orphan rows removed)",
    ]
    assert upgrade_ml_tables(engine) == []
    test_ml_tables_reference_the_project_and_embeddings_are_unique_per_chunk()
