"""Cost and abuse guard: a project's daily model spend and a user's hourly run count are capped."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.agents import llm
from app.config import get_settings
from app.main import app
from app.models import AgentRun, ChatMessage, ProjectMember, Review

from .conftest import auth, make_user
from .fakes import FakeAnthropic, text, turn


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fake():
    f = FakeAnthropic(turn(text("Fine.")))
    llm.set_client_factory(lambda: f)
    return f


def _endpoints(project, submission):
    base = f"/api/projects/{project.id}"
    return [
        (f"{base}/chat", {"message": "hi"}),
        (f"{base}/agents/scope/run", {"task": "refine"}),
        (f"{base}/submissions/{submission.id}/review", {}),
        (f"{base}/checkin", None),
    ]


def test_settings_defaults():
    settings = get_settings()
    assert settings.max_daily_cost_usd_per_project == 5.0
    assert settings.max_runs_per_hour_per_user == 30


def test_daily_project_budget_blocks_every_agent_entry_point(
    client, session, project, submission, student, fake
):
    now = datetime.now(UTC)
    session.add_all(
        [
            AgentRun(project_id=project.id, agent="mentor", status="done", cost_usd=3.0, started_at=now),
            AgentRun(project_id=project.id, agent="scope", status="done", cost_usd=2.5, started_at=now),
            # Yesterday's spend does not count towards today.
            AgentRun(
                project_id=project.id,
                agent="scope",
                status="done",
                cost_usd=100.0,
                started_at=now - timedelta(days=1, hours=1),
            ),
        ]
    )
    session.commit()
    reviews_before = len(session.exec(select(Review)).all())
    for url, body in _endpoints(project, submission):
        res = client.post(url, json=body, headers=auth(student))
        assert res.status_code == 429, url
        assert not res.headers["content-type"].startswith("text/event-stream")
        assert "daily" in res.json()["detail"].lower()
        assert int(res.headers["retry-after"]) > 0
    assert fake.messages.calls == []
    assert session.exec(select(ChatMessage)).all() == []
    assert len(session.exec(select(Review)).all()) == reviews_before


def test_spend_below_the_budget_is_allowed(client, session, project, student, fake):
    session.add(AgentRun(project_id=project.id, agent="mentor", status="done", cost_usd=4.99))
    session.commit()
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert res.status_code == 200


def test_hourly_user_run_limit(client, session, project, student, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_runs_per_hour_per_user", 2)
    now = datetime.now(UTC)
    other = make_user(session, "other@uni.test")
    session.add(ProjectMember(project_id=project.id, user_id=other.id))
    session.add_all(
        [
            AgentRun(project_id=project.id, agent="mentor", user_id=student.id, started_at=now),
            # Delegated child runs, old runs and other users' runs do not count.
            AgentRun(project_id=project.id, agent="mentor", user_id=student.id, started_at=now),
            AgentRun(
                project_id=project.id,
                agent="mentor",
                user_id=student.id,
                started_at=now - timedelta(hours=2),
            ),
            AgentRun(project_id=project.id, agent="mentor", user_id=other.id, started_at=now),
        ]
    )
    session.commit()
    first, second = session.exec(
        select(AgentRun).where(AgentRun.user_id == student.id).order_by(AgentRun.id)
    ).all()[:2]
    second.parent_run_id = first.id
    session.add(second)
    session.commit()

    ok = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert ok.status_code == 200
    run = session.exec(select(AgentRun).order_by(AgentRun.id.desc())).first()
    assert run.user_id == student.id  # the run is attributed to the user who started it

    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "again"}, headers=auth(student))
    assert res.status_code == 429
    assert "hour" in res.json()["detail"].lower()
    assert int(res.headers["retry-after"]) > 0
    # Another user is not affected by this user's runs.
    res = client.post(f"/api/projects/{project.id}/agents/scope/run", json={"task": "t"}, headers=auth(other))
    assert res.status_code == 200


def test_checkin_without_llm_is_not_limited(client, session, project, student, monkeypatch):
    llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", None)
    session.add(AgentRun(project_id=project.id, agent="mentor", status="done", cost_usd=50.0))
    session.commit()
    res = client.post(f"/api/projects/{project.id}/checkin", headers=auth(student))
    assert res.status_code == 200


async def test_scheduled_checkin_over_budget_uses_the_template(session, project, fake):
    from app.services.checkin import run_checkin

    session.add(AgentRun(project_id=project.id, agent="mentor", status="done", cost_usd=9.0))
    session.commit()
    nudge = await run_checkin(session, project, commit_counter=_no_commits)
    assert nudge.data["source"] == "template"
    assert fake.messages.calls == []


async def _no_commits(url, since):
    return 0
