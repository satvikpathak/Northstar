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
