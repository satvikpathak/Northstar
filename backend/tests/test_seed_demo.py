from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.config import get_settings
from app.main import app
from app.models import (
    DatasetCandidate,
    Milestone,
    Nudge,
    Paper,
    Project,
    Review,
    ScopeVersion,
    Submission,
    User,
)
from app.seeds.loader import seed_checklists, seed_demo


def test_seed_demo_builds_a_live_looking_workspace(session):
    seed_checklists(session)
    assert seed_demo(session, today=date(2026, 3, 2)) is True
    assert seed_demo(session) is False  # only into an empty database

    assert {u.email for u in session.exec(select(User))} == {
        "student@demo.edu",
        "faculty@demo.edu",
        "admin@demo.edu",
    }
    project = session.exec(select(Project)).one()
    assert project.title == "Crop Disease Detection from Leaf Images"
    assert project.start_date < date(2026, 3, 2) < project.deadline
    assert session.exec(select(ScopeVersion).where(ScopeVersion.accepted)).one().version == 1
    milestones = session.exec(select(Milestone)).all()
    assert len(milestones) == 6
    assert all(m.start_date <= m.due_date <= project.deadline for m in milestones)
    assert {m.status for m in milestones} == {"done", "in_progress", "todo"}
    assert len(session.exec(select(DatasetCandidate)).all()) == 3
    assert len(session.exec(select(Paper)).all()) == 2
    assert session.exec(select(Submission)).one().kind == "text"
    review = session.exec(select(Review)).one()
    assert review.status == "done"
    assert 0 < review.overall_score < 100
    assert all({"item_id", "status", "score", "evidence", "feedback"} <= item.keys() for item in review.items)
    assert len(session.exec(select(Nudge)).all()) == 1


def test_demo_users_can_log_in_and_see_the_project(client, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "seed_demo", True)
    with TestClient(app) as seeded:  # the lifespan seeds checklists and the demo
        login = seeded.post("/api/auth/login", json={"email": "student@demo.edu", "password": "demo1234"})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        projects = seeded.get("/api/projects", headers=headers).json()
        assert len(projects) == 1
        assert projects[0]["progress_pct"] > 0
        assert projects[0]["next_milestone"]["key"] == "M3"
        assert projects[0]["open_nudges"] == 1
        detail = seeded.get(f"/api/projects/{projects[0]['id']}", headers=headers).json()
        assert detail["latest_review"]["verdict"] == "Needs work"
        assert detail["checklist"]["slug"] == "capstone-default"

        faculty = seeded.post("/api/auth/login", json={"email": "faculty@demo.edu", "password": "demo1234"})
        rows = seeded.get(
            "/api/faculty/overview", headers={"Authorization": f"Bearer {faculty.json()['token']}"}
        ).json()
        assert rows[0]["last_review_score"] == detail["latest_review"]["overall_score"]


def test_no_demo_when_disabled(client, session):
    assert session.exec(select(User)).all() == []


def test_demo_is_never_seeded_in_production(client, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "seed_demo", True)
    monkeypatch.setattr(get_settings(), "environment", "production")
    # Production now refuses to start at all with SEED_DEMO on (app.config.production_problems).
    with pytest.raises(RuntimeError, match="SEED_DEMO"):
        with TestClient(app):
            pass
    assert session.exec(select(User)).all() == []
