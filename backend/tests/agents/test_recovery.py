"""Runs and reviews left `running` by a crash or restart are closed at startup."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import engine
from app.main import app
from app.models import AgentRun, Review

INTERRUPTED = "Interrupted by a server restart"


def test_startup_fails_runs_and_reviews_left_running(session, project, submission, checklist):
    running = AgentRun(project_id=project.id, agent="mentor", status="running")
    done = AgentRun(project_id=project.id, agent="scope", status="done", final_text="ok")
    session.add_all([running, done])
    session.commit()
    review = Review(project_id=project.id, submission_id=submission.id, checklist_id=checklist.id)
    finished = Review(
        project_id=project.id, submission_id=submission.id, checklist_id=checklist.id, status="done"
    )
    session.add_all([review, finished])
    session.commit()
    ids = running.id, done.id, review.id, finished.id

    with TestClient(app):
        pass

    with Session(engine) as db:
        stale = db.get(AgentRun, ids[0])
        assert stale.status == "failed"
        assert stale.error == INTERRUPTED
        assert stale.finished_at is not None
        kept = db.get(AgentRun, ids[1])
        assert (kept.status, kept.error) == ("done", None)
        assert db.get(Review, ids[2]).status == "failed"
        assert db.get(Review, ids[3]).status == "done"


def test_a_starting_replica_leaves_recent_runs_of_other_replicas_alone(
    session, project, submission, checklist, monkeypatch
):
    """With two instances (zero-downtime deploy), a new one must not fail a run the old one still streams.

    A run lives inside its HTTP request, so only runs older than INTERRUPTED_RUN_GRACE_S (longer than any
    run in production) can be stale.
    """
    from datetime import timedelta

    from app.config import get_settings
    from app.models import utcnow

    monkeypatch.setattr(get_settings(), "interrupted_run_grace_s", 960)
    old = utcnow() - timedelta(seconds=1000)
    live = AgentRun(project_id=project.id, agent="mentor", status="running")
    stale = AgentRun(project_id=project.id, agent="mentor", status="running", started_at=old)
    live_review = Review(project_id=project.id, submission_id=submission.id, checklist_id=checklist.id)
    stale_review = Review(
        project_id=project.id, submission_id=submission.id, checklist_id=checklist.id, created_at=old
    )
    session.add_all([live, stale, live_review, stale_review])
    session.commit()
    ids = live.id, stale.id, live_review.id, stale_review.id

    with TestClient(app):
        pass

    with Session(engine) as db:
        assert db.get(AgentRun, ids[0]).status == "running"
        assert db.get(AgentRun, ids[1]).status == "failed"
        assert db.get(Review, ids[2]).status == "running"
        assert db.get(Review, ids[3]).status == "failed"


def test_the_periodic_sweep_closes_orphans_but_not_this_process_live_runs(
    session, project, submission, checklist
):
    """After a crash the restart leaves recent orphans alone (the grace), so a later sweep must close them
    once they are older than the grace, while runs this process still streams stay open however old."""
    from datetime import timedelta

    from app.agents import runtime
    from app.models import utcnow

    old = utcnow() - timedelta(seconds=1000)
    orphan = AgentRun(project_id=project.id, agent="mentor", status="running", started_at=old)
    mine = AgentRun(project_id=project.id, agent="mentor", status="running", started_at=old)
    reviews = [
        Review(project_id=project.id, submission_id=submission.id, checklist_id=checklist.id, created_at=old)
        for _ in range(2)
    ]
    session.add_all([orphan, mine, *reviews])
    session.commit()
    ids = orphan.id, mine.id, reviews[0].id, reviews[1].id

    runtime.LIVE_RUNS.add(ids[1])
    runtime.LIVE_REVIEWS.add(ids[3])
    try:
        assert runtime.sweep_interrupted(grace_s=960) == (1, 1)
    finally:
        runtime.LIVE_RUNS.discard(ids[1])
        runtime.LIVE_REVIEWS.discard(ids[3])

    with Session(engine) as db:
        assert db.get(AgentRun, ids[0]).status == "failed"
        assert db.get(AgentRun, ids[1]).status == "running"
        assert db.get(Review, ids[2]).status == "failed"
        assert db.get(Review, ids[3]).status == "running"


def test_a_run_is_live_only_while_it_streams(client, project, student, monkeypatch):
    from app.agents import llm, runtime

    from .conftest import auth
    from .fakes import FakeAnthropic, text, turn

    fake = FakeAnthropic(turn(text("Hello.")))
    llm.set_client_factory(lambda: fake)
    seen: list[bool] = []
    original = runtime.AgentRuntime._loop

    async def spy(self, state, *args, **kwargs):
        seen.append(state.run.id in runtime.LIVE_RUNS)
        async for event in original(self, state, *args, **kwargs):
            yield event

    monkeypatch.setattr(runtime.AgentRuntime, "_loop", spy)
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert res.status_code == 200
    assert seen == [True]
    assert not runtime.LIVE_RUNS
