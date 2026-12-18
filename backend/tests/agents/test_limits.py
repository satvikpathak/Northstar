"""Cost and abuse guard: a project's daily model spend and a user's hourly run count are capped."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.agents import llm
from app.agents.runtime import AgentRuntime
from app.config import get_settings
from app.main import app
from app.models import AgentRun, ChatMessage, ModelCallLedger, Project, ProjectMember, Review

from .conftest import auth, make_user
from .fakes import FakeAnthropic, text, tool_use, turn


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fake():
    f = FakeAnthropic(turn(text("Fine.")))
    llm.set_client_factory(lambda: f)
    return f


def spend(project_id, usd, at=None):
    """A settled model call in the spend ledger (what the caps read)."""
    return ModelCallLedger(
        kind="call",
        project_id=project_id,
        status="settled",
        model="claude-opus-5-5",
        reserved_usd=usd,
        actual_usd=usd,
        created_at=at or datetime.now(UTC),
    )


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
    assert settings.max_daily_cost_usd_global == 3.0


def test_daily_project_budget_blocks_every_agent_entry_point(
    client, session, project, submission, student, fake, monkeypatch
):
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_global", 0)  # test the project cap on its own
    now = datetime.now(UTC)
    session.add_all(
        [
            spend(project.id, 3.0, at=now),
            spend(project.id, 2.5, at=now),
            spend(project.id, 100.0, at=now - timedelta(days=1, hours=1)),  # yesterday does not count
        ]
    )
    session.commit()
    reviews_before = len(session.exec(select(Review)).all())
    for url, body in _endpoints(project, submission):
        res = client.post(url, json=body, headers=auth(student))
        assert res.status_code == 429, url
        assert not res.headers["content-type"].startswith("text/event-stream")
        assert "This project has used its daily AI budget" in res.json()["detail"]
        assert int(res.headers["retry-after"]) > 0
    assert fake.messages.calls == []
    assert session.exec(select(ChatMessage)).all() == []
    assert len(session.exec(select(Review)).all()) == reviews_before


def test_global_daily_budget_blocks_every_project(client, session, project, submission, student, fake):
    # Spend on OTHER projects (and project-less runs) counts towards the global cap of $3.00 a day.
    other_owner = make_user(session, "other@uni.test")
    other = Project(
        owner_id=other_owner.id,
        title="Other",
        idea="x",
        start_date=project.start_date,
        deadline=project.deadline,
        checklist_id=project.checklist_id,
    )
    session.add(other)
    session.commit()
    session.add_all(
        [
            spend(other.id, 2.0),
            spend(None, 1.0),
        ]
    )
    session.commit()
    for url, body in _endpoints(project, submission):
        res = client.post(url, json=body, headers=auth(student))
        assert res.status_code == 429, url
        assert "all projects" in res.json()["detail"]
        assert "$" not in res.json()["detail"]  # platform-wide spend is not shown to students
        assert int(res.headers["retry-after"]) > 0
    assert fake.messages.calls == []


def test_global_budget_can_be_turned_off(client, session, project, student, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_global", 0)
    session.add(spend(None, 50.0))
    session.commit()
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert res.status_code == 200


async def test_a_running_agent_stops_when_the_daily_budget_is_used_up(session, project):
    # The first turn alone costs $4.00 (1M Opus input tokens), above the $3.00 global cap, so the run stops
    # before its second model call instead of running on past the budget.
    f = FakeAnthropic(
        turn(tool_use("get_project_state", {}), stop="tool_use", usage=(1_000_000, 0, 0, 0)),
        turn(text("never reached")),
    )
    runtime = AgentRuntime(client_factory=lambda: f)
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert len(f.messages.calls) == 1
    finished = events[-1]["data"]
    assert finished["status"] == "failed" and "all projects" in finished["error"]
    assert any(e["type"] == "error" and "daily AI budget" in e["data"]["message"] for e in events)


def test_spend_below_the_budget_is_allowed(client, session, project, student, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_global", 10.0)  # only the project cap here
    session.add(spend(project.id, 3.5))  # $3.50 + the first call (two attempts, ~$1.10) stays under $5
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
            ModelCallLedger(kind="run_start", user_id=student.id, project_id=project.id, created_at=now),
            # Old runs and other users' runs do not count (delegated runs never write a run_start row).
            ModelCallLedger(
                kind="run_start",
                user_id=student.id,
                project_id=project.id,
                created_at=now - timedelta(hours=2),
            ),
            ModelCallLedger(kind="run_start", user_id=other.id, project_id=project.id, created_at=now),
        ]
    )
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
    session.add(spend(project.id, 50.0))
    session.commit()
    res = client.post(f"/api/projects/{project.id}/checkin", headers=auth(student))
    assert res.status_code == 200


async def test_scheduled_checkin_over_budget_uses_the_template(session, project, fake):
    from app.services.checkin import run_checkin

    session.add(spend(project.id, 9.0))
    session.commit()
    nudge = await run_checkin(session, project, commit_counter=_no_commits)
    assert nudge.data["source"] == "template"
    assert fake.messages.calls == []


async def _no_commits(url, since):
    return 0


async def test_checkin_on_the_users_own_key_skips_the_shared_global_cap(session, project, student):
    from app.services.checkin import run_checkin

    session.add(spend(None, 5.0))  # every user together spent past the $3.00 shared cap today
    session.commit()
    server = FakeAnthropic(turn(text("Keep going.")))
    llm.set_client_factory(lambda: server)  # a server-paid client is held to the shared cap
    nudge = await run_checkin(session, project, commit_counter=_no_commits, user_id=student.id)
    assert nudge.data["source"] == "template" and server.messages.calls == []

    own = FakeAnthropic(turn(text("Keep going.")))
    own.own_key = True  # the user's own key: their spend is theirs, the shared cap does not apply
    llm.set_client_factory(lambda: own)
    nudge = await run_checkin(session, project, commit_counter=_no_commits, user_id=student.id)
    assert nudge.data["source"] == "llm" and len(own.messages.calls) == 1


def test_spend_on_users_own_keys_does_not_count_towards_the_shared_global_cap(session, project):
    from app.services import spend_ledger
    from app.services.usage_limits import global_cost_today, project_cost_today

    bind = session.get_bind()
    own, problem = spend_ledger.reserve(
        bind, model="claude-opus-5-5", amount=2.5, project_id=project.id, user_id=None, include_global=False
    )
    assert problem is None
    spend_ledger.settle(bind, own, 2.5)
    server, problem = spend_ledger.reserve(
        bind, model="claude-opus-5-5", amount=1.0, project_id=project.id, user_id=None
    )
    assert problem is None
    spend_ledger.settle(bind, server, 1.0)
    session.expire_all()
    assert global_cost_today(session) == pytest.approx(1.0)  # only the server-paid call
    assert project_cost_today(session, project.id) == pytest.approx(3.5)  # the project cap still sees both
    # a server-paid call that fits under $3.00 because the BYOK $2.50 is not counted
    _, problem = spend_ledger.reserve(
        bind, model="claude-opus-5-5", amount=1.5, project_id=None, user_id=None
    )
    assert problem is None
