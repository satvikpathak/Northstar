"""Races found in review: a delete that commits between the owner check and the write (SQLite has no row
locks), a dataset deleted while its project is being rescored, and two rescores of one project where the
background one must not drop the inputs the agent's one stored. Plus the process-wide cap on model calls."""

import threading
import time

import numpy as np
import pytest
from sqlalchemy import func
from sqlmodel import Session, select

from app.db import engine
from app.ml import encoder as encoder_module
from app.ml import service, store
from app.ml.models import Embedding, MLScore
from app.ml.service import rescore_project
from app.ml.store import ChunkIn, ensure_chunks
from app.models import DatasetCandidate, Project, Submission


def _count(model) -> int:
    with Session(engine) as db:
        return db.exec(select(func.count()).select_from(model)).one()


# On SQLite the interleavings below are simulated in one thread over the tests' single shared connection: they
# exercise the re-check and orphan clean-up code, not SQLite's own locking (with separate connections SQLite's
# write lock makes the delete wait or fail as busy). On Postgres the owner row is locked before
# the write, so the same delete would wait on this test's own transaction: the Postgres tests run it in a
# second thread and check that it waits, then removes what was written.
sqlite_only = pytest.mark.skipif(
    engine.dialect.name == "postgresql", reason="Postgres: see the threaded tests"
)
postgres_only = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs Postgres row locks")


def _datasets(session, project):
    rows = [
        DatasetCandidate(
            project_id=project.id, source="web", name=n, url=f"https://x.test/{i}", description=d
        )
        for i, (n, d) in enumerate([("PlantVillage", "Leaf photos of plant diseases"), ("Stocks", "Prices")])
    ]
    session.add_all(rows)
    session.commit()
    return rows


@sqlite_only
def test_delete_committed_between_check_and_write_leaves_no_rows(session, project, monkeypatch):
    sub = Submission(project_id=project.id, kind="text", stage="proposal", title="R", text="Some text here.")
    session.add(sub)
    session.commit()
    sid = sub.id
    real = store.owner_alive
    calls = {"n": 0}

    def check_then_delete(*args, **kwargs):
        alive = real(*args, **kwargs)
        calls["n"] += 1
        if calls["n"] == 1:  # the delete commits right after the first (passing) check
            with Session(engine) as other:
                other.delete(other.get(Submission, sid))
                other.commit()
        return alive

    monkeypatch.setattr(store, "owner_alive", check_then_delete)
    ensure_chunks(session, "submission", sid, project.id, [ChunkIn("Some text here.")])
    session.commit()
    assert _count(Embedding) == 0


@sqlite_only
def test_dataset_deleted_during_rescore_gets_no_score(session, project, monkeypatch):
    doomed, _ = _datasets(session, project)
    doomed_id = doomed.id
    real_rank = service.rank

    def rank_then_delete(*args, **kwargs):
        out = real_rank(*args, **kwargs)
        with Session(engine) as other:
            other.delete(other.get(DatasetCandidate, doomed_id))
            other.commit()
        return out

    monkeypatch.setattr(service, "rank", rank_then_delete)
    rescore_project(session, project)
    with Session(engine) as db:
        owners = {(s.owner_type, s.owner_id) for s in db.exec(select(MLScore))}
    assert ("dataset", doomed_id) not in owners and len(owners) == 1


def test_background_rescore_keeps_inputs_an_agent_rescore_stored_meanwhile(session, project, monkeypatch):
    plant, _ = _datasets(session, project)
    pid, key = project.id, ("dataset", plant.id)
    rescore_project(session, project)  # rows exist, no Hub downloads yet
    real_rank = service.rank
    state = {"done": False}

    def rank_with_agent_save(*args, **kwargs):
        if not state["done"]:  # the agent's save rescored with downloads while this refresh was ranking
            state["done"] = True
            with Session(engine, expire_on_commit=False) as other:
                rescore_project(other, other.get(Project, pid), {key: {"downloads": 12345}})
        return real_rank(*args, **kwargs)

    monkeypatch.setattr(service, "rank", rank_with_agent_save)
    rescore_project(session, project)  # the background refresh: no inputs of its own
    with Session(engine) as db:
        row = db.exec(select(MLScore).where(MLScore.owner_id == plant.id)).one()
    assert row.inputs.get("downloads") == 12345
    assert service.scores_stale(session, project)  # its score did not use the downloads: recompute next


def test_model_calls_are_capped_across_threads(monkeypatch):
    monkeypatch.setattr(encoder_module, "_slots", threading.BoundedSemaphore(2))
    active, peak, lock = [0], [0], threading.Lock()

    class SlowModel:
        def embed(self, texts, batch_size=None):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            with lock:
                active[0] -= 1
            return [np.ones(4, dtype=np.float32) for _ in texts]

    enc = encoder_module.FastEmbedEncoder.__new__(encoder_module.FastEmbedEncoder)
    enc.dim, enc._batch_size = 4, 8
    enc._load = lambda: SlowModel()
    threads = [threading.Thread(target=enc.encode, args=(["x"],)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 2


def _delete_in_thread(model, row_id) -> threading.Event:
    done = threading.Event()

    def run() -> None:
        with Session(engine) as db:
            db.delete(db.get(model, row_id))
            db.commit()
        done.set()

    threading.Thread(target=run).start()
    return done


@postgres_only
def test_submission_delete_waits_for_the_indexer_then_removes_its_rows(session, project):
    sub = Submission(project_id=project.id, kind="text", stage="proposal", title="R", text="Some text.")
    session.add(sub)
    session.commit()
    sid = sub.id
    ensure_chunks(
        session, "submission", sid, project.id, [ChunkIn("Some text.")]
    )  # owner locked, rows written
    deleted = _delete_in_thread(Submission, sid)
    assert not deleted.wait(0.5)  # blocked by the indexer's lock on the submission row
    session.commit()
    assert deleted.wait(5)
    assert _count(Embedding) == 0


@postgres_only
def test_dataset_delete_waits_for_the_rescore_then_removes_its_score(session, project, monkeypatch):
    doomed, _ = _datasets(session, project)
    doomed_id = doomed.id
    real_commit = session.commit
    waiting = {}

    def commit_after_delete_started() -> None:
        if "done" not in waiting:  # rescore_project's commit: start the delete first, then commit
            waiting["done"] = _delete_in_thread(DatasetCandidate, doomed_id)
            assert not waiting["done"].wait(0.5)  # blocked by the rescore's lock on the dataset row
        real_commit()

    monkeypatch.setattr(session, "commit", commit_after_delete_started)
    rescore_project(session, project)
    assert waiting["done"].wait(5)
    with Session(engine) as db:
        owners = {(s.owner_type, s.owner_id) for s in db.exec(select(MLScore))}
    assert ("dataset", doomed_id) not in owners and len(owners) == 1


@postgres_only
def test_indexer_waits_for_an_erasure_that_started_first(session, project):
    """Erasure locks the project before deleting children, so an indexer that starts later waits for it
    and then writes nothing (no deadlock between the two lock orders)."""
    from app.api.projects import delete_project_rows

    sub = Submission(project_id=project.id, kind="text", stage="proposal", title="R", text="Some text.")
    session.add(sub)
    session.commit()
    pid, sid = project.id, sub.id
    session.rollback()
    started, release, done = threading.Event(), threading.Event(), threading.Event()

    def erase() -> None:
        with Session(engine) as db:
            delete_project_rows(db, db.get(Project, pid))
            started.set()
            release.wait(5)
            db.commit()
        done.set()

    threading.Thread(target=erase).start()
    assert started.wait(5)
    result: dict = {}

    def index() -> None:
        with Session(engine) as db:
            result["rows"] = ensure_chunks(db, "submission", sid, pid, [ChunkIn("Some text.")])
            db.commit()

    indexer = threading.Thread(target=index)
    indexer.start()
    indexer.join(0.5)
    assert indexer.is_alive()  # waiting on the erasure's project lock
    release.set()
    assert done.wait(5)
    indexer.join(5)
    assert not indexer.is_alive() and "rows" in result
    assert _count(Embedding) == 0
