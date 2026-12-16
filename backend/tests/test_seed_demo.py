from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.config import get_settings
from app.main import app
from app.ml.models import MLScore
from app.models import (
    AgentRun,
    DatasetCandidate,
    Health,
    Milestone,
    Nudge,
    Paper,
    Project,
    ProjectStatus,
    Proposal,
    Review,
    ScopeVersion,
    Submission,
    User,
)
from app.seeds.loader import seed_checklists, seed_demo


def test_seed_demo_creates_only_real_inputs(session):
    """The seed types the inputs a team would type (accounts, idea, checklist, a report). Every output (scope,
    datasets, plan, review, check-in) must come from the real agents and ML: `python -m app.cli demo-run`."""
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
    assert project.idea and project.course and project.team_size == 3
    assert project.start_date < date(2026, 3, 2) < project.deadline
    assert project.checklist_id is not None
    assert project.status == ProjectStatus.ideation and project.health == Health.unknown
    assert project.last_checkin_at is None
    submission = session.exec(select(Submission)).one()
    assert submission.kind == "text" and submission.milestone_id is None and len(submission.text) > 500
    for model in (ScopeVersion, Milestone, DatasetCandidate, Paper, Review, Nudge, Proposal, AgentRun):
        assert session.exec(select(model)).all() == [], f"{model.__name__} must come from the agents"
    assert session.exec(select(MLScore)).all() == []


def test_demo_users_can_log_in_and_see_the_project(client, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "seed_demo", True)
    with TestClient(app) as seeded:  # the lifespan seeds checklists and the demo
        login = seeded.post("/api/auth/login", json={"email": "student@demo.edu", "password": "demo1234"})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        projects = seeded.get("/api/projects", headers=headers).json()
        assert len(projects) == 1
        assert projects[0]["progress_pct"] == 0 and projects[0]["next_milestone"] is None
        assert projects[0]["open_nudges"] == 0
        detail = seeded.get(f"/api/projects/{projects[0]['id']}", headers=headers).json()
        assert detail["latest_review"] is None and detail["scope"] is None
        assert detail["checklist"]["slug"] == "capstone-default"

        faculty = seeded.post("/api/auth/login", json={"email": "faculty@demo.edu", "password": "demo1234"})
        rows = seeded.get(
            "/api/faculty/overview", headers={"Authorization": f"Bearer {faculty.json()['token']}"}
        ).json()
        assert rows[0]["last_review_score"] is None and rows[0]["runs_count"] == 0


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
