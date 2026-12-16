"""Demo extras: the health demo flag follows the real demo accounts; the scripted chat seeds traced runs."""

import asyncio

from fastapi.testclient import TestClient
from sqlmodel import select

from app.agents import fake_llm, llm
from app.config import get_settings
from app.main import app
from app.models import AgentRun, AgentStep, ChatMessage
from app.seeds.demo_runs import seed_demo_runs
from app.seeds.loader import seed_checklists, seed_demo


def test_health_offers_the_demo_only_when_the_demo_accounts_exist(session, monkeypatch, student):
    monkeypatch.setattr(get_settings(), "seed_demo", True)
    with TestClient(app) as client:
        # The database already had a user, so the demo was never seeded: no one-click demo sign-in.
        assert client.get("/api/health").json()["demo"] is False


def test_health_demo_flag_with_seeded_accounts(session, monkeypatch):
    monkeypatch.setattr(get_settings(), "seed_demo", True)
    with TestClient(app) as client:  # empty database: the lifespan seeds the demo
        assert client.get("/api/health").json()["demo"] is True
        monkeypatch.setattr(get_settings(), "environment", "production")
        assert client.get("/api/health").json()["demo"] is False


def test_demo_runs_need_the_scripted_model(session):
    seed_checklists(session)
    seed_demo(session)
    assert asyncio.run(seed_demo_runs()) == 0  # no LLM_FAKE: never a model call
    assert session.exec(select(AgentRun)).all() == []


def test_demo_runs_seed_traced_runs_and_a_chat(session, monkeypatch):
    seed_checklists(session)
    seed_demo(session)
    monkeypatch.setenv("LLM_FAKE", "1")
    monkeypatch.setenv("LLM_FAKE_DELAY_MS", "0")
    assert fake_llm.install_from_env(is_production=False)
    try:
        runs = asyncio.run(seed_demo_runs())
        assert asyncio.run(seed_demo_runs()) == 0  # once only
    finally:
        llm.set_client_factory(None)
    assert runs == 4
    rows = session.exec(select(AgentRun)).all()
    assert {r.agent for r in rows} == {"mentor", "scope", "planner"}
    assert all(r.status == "done" for r in rows)
    assert session.exec(select(AgentStep)).first() is not None
    chat = session.exec(select(ChatMessage).order_by(ChatMessage.id)).all()
    assert [m.role for m in chat] == ["user", "assistant", "user", "assistant"]
    assert all(m.run_id for m in chat if m.role == "assistant")


def test_demo_runs_finish_after_a_crash_and_never_delete_chat(session, monkeypatch):
    seed_checklists(session)
    seed_demo(session)
    from app.models import Project

    pid = session.exec(select(Project.id)).one()
    # A crashed start stored the first question with its reply; the student also wrote something.
    session.add(
        ChatMessage(project_id=pid, role="user", content="What should we focus on this week?", agent="mentor")
    )
    session.add(ChatMessage(project_id=pid, role="assistant", content="Earlier reply", agent="mentor"))
    session.add(ChatMessage(project_id=pid, role="user", content="My own question", agent="mentor"))
    session.commit()
    monkeypatch.setenv("LLM_FAKE", "1")
    monkeypatch.setenv("LLM_FAKE_DELAY_MS", "0")
    assert fake_llm.install_from_env(is_production=False)
    try:
        assert asyncio.run(seed_demo_runs()) == 2  # only the missing question: mentor + planner
        assert asyncio.run(seed_demo_runs()) == 0
    finally:
        llm.set_client_factory(None)
    contents = [m.content for m in session.exec(select(ChatMessage).order_by(ChatMessage.id))]
    assert contents[:3] == ["What should we focus on this week?", "Earlier reply", "My own question"]
    assert contents.count("Plan our milestones so we hit the deadline") == 1
    assert len(contents) == 5
