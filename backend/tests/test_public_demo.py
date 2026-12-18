"""The public read-only demo (PUBLIC_DEMO=1): one-click sessions, real data, no writes, no model calls."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.auth import verify_password
from app.config import get_settings
from app.models import (
    AgentRun,
    AgentStep,
    Checklist,
    ModelCallLedger,
    Paper,
    Project,
    Review,
    ScopeVersion,
    User,
)
from app.seeds.loader import seed_checklists
from app.services import public_demo

READ_ONLY = "This is a read-only demo. Sign up free to make your own."


@pytest.fixture
def demo_on(monkeypatch, session):
    monkeypatch.setattr(get_settings(), "public_demo", True)
    seed_checklists(session)
    public_demo.ensure_public_demo(session)
    return session


def _session(client, role="student"):
    res = client.post("/api/demo/session", json={"role": role})
    assert res.status_code == 200, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]


def test_off_by_default_no_accounts_no_endpoint(client, session):
    assert get_settings().public_demo is False
    assert public_demo.ensure_public_demo(session) is False
    assert session.exec(select(User)).all() == []
    assert client.post("/api/demo/session", json={"role": "student"}).status_code == 404
    assert client.get("/api/health").json()["demo"] is False


def test_workspace_is_a_real_project_with_agent_output(demo_on, client):
    session = demo_on
    project = session.exec(select(Project)).one()
    assert project.start_date == date.today() - timedelta(days=1)  # dates follow the day it loads
    assert session.exec(select(ScopeVersion)).all() and session.exec(select(Paper)).all()
    assert session.exec(select(Review)).one().run_id is not None
    runs = session.exec(select(AgentRun)).all()
    assert runs and all(r.model.startswith("claude-") and r.cost_usd > 0 for r in runs)
    assert len(session.exec(select(AgentStep)).all()) > 100
    assert client.get("/api/health").json()["demo"] is True


def test_reloading_is_idempotent_and_refreshes_an_old_workspace(demo_on):
    session = demo_on
    assert public_demo.ensure_public_demo(session) is False  # already fresh: nothing changes
    assert len(session.exec(select(Project)).all()) == 1
    later = date.today() + timedelta(days=public_demo.REFRESH_AFTER_DAYS + 3)
    assert public_demo.ensure_public_demo(session, today=later) is True
    projects = session.exec(select(Project)).all()
    assert len(projects) == 1 and projects[0].start_date == later - timedelta(days=1)
    assert len(session.exec(select(User)).all()) == 2


def test_demo_accounts_cannot_sign_in_with_any_password(demo_on, client):
    for email in public_demo.DEMO_EMAILS:
        user = demo_on.exec(select(User).where(User.email == email)).one()
        assert not verify_password("", user.password_hash) and not verify_password(
            "demo1234", user.password_hash
        )
        res = client.post("/api/auth/login", json={"email": email, "password": "demo1234"})
        assert res.status_code == 401


def test_one_click_session_for_student_and_faculty(demo_on, client):
    headers, user = _session(client, "student")
    assert user["demo"] is True and user["role"] == "student"
    projects = client.get("/api/projects", headers=headers).json()
    assert len(projects) == 1
    headers, user = _session(client, "faculty")
    assert user["role"] == "faculty" and user["demo"] is True
    assert len(client.get("/api/faculty/overview", headers=headers).json()) == 1
    assert client.post("/api/demo/session", json={"role": "admin"}).status_code == 422


def test_the_session_endpoint_is_rate_limited_per_ip(demo_on, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_session_rate_limit_ip", 2)
    assert client.post("/api/demo/session", json={"role": "student"}).status_code == 200
    assert client.post("/api/demo/session", json={"role": "student"}).status_code == 200
    res = client.post("/api/demo/session", json={"role": "student"})
    assert res.status_code == 429 and int(res.headers["retry-after"]) > 0


def test_demo_faculty_never_sees_real_projects(demo_on, client, make_project, student):
    real = make_project(student, title="A real team's private project")
    headers, _ = _session(client, "faculty")
    titles = [p["title"] for p in client.get("/api/projects", headers=headers).json()]
    assert real.title not in titles
    assert all(
        row["title"] != real.title for row in client.get("/api/faculty/overview", headers=headers).json()
    )
    assert client.get(f"/api/projects/{real.id}", headers=headers).status_code == 404
    assert client.get("/api/stats/usage", headers=headers).json()["totals"]["runs"] == 8  # demo runs only
    # Real staff still see the demo project like any other.


def test_every_write_is_refused_politely(demo_on, client):
    headers, _ = _session(client, "student")
    pid = client.get("/api/projects", headers=headers).json()[0]["id"]
    detail = client.get(f"/api/projects/{pid}", headers=headers).json()
    writes = [
        ("POST", "/api/projects", {"title": "x", "idea": "y" * 20}),
        ("PATCH", f"/api/projects/{pid}", {"title": "Renamed"}),
        ("DELETE", f"/api/projects/{pid}", None),
        ("POST", f"/api/projects/{pid}/duplicate", None),
        ("POST", f"/api/projects/{pid}/members", {"email": "a@b.c"}),
        ("POST", f"/api/projects/{pid}/checkin", None),
        ("PUT", "/api/account/ai-key", {"provider": "openai", "api_key": "sk-test-0123456789abcd"}),
        ("PATCH", "/api/account/ai-key", {"model": "gpt-6-luna"}),
        ("DELETE", "/api/account/ai-key", None),
        ("DELETE", "/api/account", {"password": "x"}),
        ("POST", f"/api/projects/{pid}/scope", {}),
    ]
    if detail.get("scope"):
        writes.append(("POST", f"/api/projects/{pid}/scope/{detail['scope']['id']}/accept", None))
    for method, url, body in writes:
        res = client.request(method, url, json=body, headers=headers)
        assert res.status_code == 403, (method, url, res.status_code)
        assert res.json()["detail"] == READ_ONLY
    files = {"file": ("r.txt", b"report", "text/plain")}
    res = client.post(
        f"/api/projects/{pid}/submissions", data={"stage": "midterm"}, files=files, headers=headers
    )
    assert res.status_code == 403 and res.json()["detail"] == READ_ONLY
    assert demo_on.get(Project, pid).title != "Renamed"


def test_agent_actions_replay_recorded_runs_and_call_no_model(demo_on, client, monkeypatch):
    from app.agents import llm

    llm.set_client_factory(lambda: pytest.fail("a demo account must never get a model client"))
    try:
        headers, _ = _session(client, "student")
        pid = client.get("/api/projects", headers=headers).json()[0]["id"]
        sid = client.get(f"/api/projects/{pid}", headers=headers).json()
        before = demo_on.exec(select(ModelCallLedger)).all()
        runs_before = len(demo_on.exec(select(AgentRun)).all())
        res = client.post(f"/api/projects/{pid}/chat", json={"message": "How do we start?"}, headers=headers)
        assert res.status_code == 200 and "event: recorded" in res.text
        res = client.post(f"/api/projects/{pid}/agents/scope/run", json={"task": "refine"}, headers=headers)
        assert res.status_code == 200 and "event: recorded" in res.text
        demo_on.expire_all()
        assert demo_on.exec(select(ModelCallLedger)).all() == before  # no spend, no reservation
        assert len(demo_on.exec(select(AgentRun)).all()) == runs_before  # nothing written
        assert sid
    finally:
        llm.set_client_factory(None)


def test_production_allows_the_public_demo(monkeypatch):
    from app.config import production_problems

    settings = get_settings().model_copy(update={"public_demo": True})
    assert not any("PUBLIC_DEMO" in p for p in production_problems(settings))


def test_real_staff_usage_stats_leave_out_the_demo_recordings(demo_on, client, admin):
    """The demo runs were paid for when they were recorded, not by this server: real usage stays real."""
    assert client.get("/api/stats/usage", headers=admin.headers).json()["totals"]["runs"] == 0
    demo_project = demo_on.exec(select(Project)).one()
    assert client.get(f"/api/projects/{demo_project.id}", headers=admin.headers).status_code == 200


def test_demo_replays_do_not_use_up_the_per_ip_agent_run_limit(demo_on, client, monkeypatch):
    """Replays cost nothing: a visitor clicking around the demo never meets the agent-run limit."""
    monkeypatch.setattr(get_settings(), "agent_run_rate_limit_ip", 1)
    headers, _ = _session(client, "student")
    pid = client.get("/api/projects", headers=headers).json()[0]["id"]
    for _ in range(3):
        res = client.post(f"/api/projects/{pid}/chat", json={"message": "Next step?"}, headers=headers)
        assert res.status_code == 200, res.text


def test_an_existing_real_account_with_a_demo_email_is_never_adopted(monkeypatch, session, client, make_user):
    monkeypatch.setattr(get_settings(), "public_demo", True)
    seed_checklists(session)
    real = make_user(public_demo.DEMO_ACCOUNTS["student"][0])  # a real password, made before the rollout
    public_demo.ensure_public_demo(session)
    assert not public_demo.is_demo_user(real.user)
    assert client.post("/api/demo/session", json={"role": "student"}).status_code == 503
    assert session.exec(select(Project)).all() == []  # nothing loaded onto the real account
    res = client.post(
        "/api/auth/register",
        json={"email": public_demo.DEMO_ACCOUNTS["faculty"][0], "name": "X", "password": "password123"},
    )
    assert res.status_code in (409, 422)


def test_demo_faculty_cannot_read_admin_settings(demo_on, client):
    headers, _ = _session(client, "faculty")
    for url in ("/api/admin/agents", "/api/admin/tools"):
        res = client.get(url, headers=headers)
        assert res.status_code == 403, url


def test_demo_accounts_cannot_be_added_to_real_projects(demo_on, client, project, student):
    email = public_demo.DEMO_ACCOUNTS["student"][0]
    res = client.post(f"/api/projects/{project.id}/members", json={"email": email}, headers=student.headers)
    assert res.status_code == 404


def test_demo_accounts_see_only_the_seeded_checklists(demo_on, client, faculty):
    custom = {
        "slug": "secret-rubric",
        "name": "Staff rubric",
        "description": "",
        "items": [{"id": "x-1", "title": "Private item", "description": "", "weight": 1}],
    }
    assert client.post("/api/checklists", json=custom, headers=faculty.headers).status_code == 201
    headers, _ = _session(client, "student")
    slugs = [c["slug"] for c in client.get("/api/checklists", headers=headers).json()]
    assert "secret-rubric" not in slugs and "capstone-default" in slugs


def test_demo_similarity_never_looks_at_real_projects(demo_on, client, make_project, student):
    make_project(student, title="Pneumonia detection from chest X-rays, a real team")
    headers, _ = _session(client, "faculty")
    res = client.get("/api/faculty/similar-projects", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["pairs"] == [] and body["compared"] <= 1 and body["pending"] == 0


def test_a_customized_stock_checklist_stays_out_of_the_demo(monkeypatch, session, client, faculty):
    monkeypatch.setattr(get_settings(), "public_demo", True)
    seed_checklists(session)
    slug = public_demo.workspace()["checklist_slug"]
    stock = session.exec(select(Checklist).where(Checklist.slug == slug)).one()
    stock.customized = True
    session.add(stock)
    session.commit()
    public_demo.ensure_public_demo(session)
    headers, _ = _session(client, "student")
    assert slug not in [c["slug"] for c in client.get("/api/checklists", headers=headers).json()]
    assert client.get(f"/api/checklists/{stock.id}", headers=headers).status_code == 404
    pid = client.get("/api/projects", headers=headers).json()[0]["id"]
    assert session.get(Project, pid).checklist_id != stock.id
    assert session.exec(select(Review).where(Review.project_id == pid)).all() == []
