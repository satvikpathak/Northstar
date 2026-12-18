"""LLM_FAKE=1: the scripted demo model drives real runs end to end (test/demo only, never in production)."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.agents import fake_llm, llm
from app.main import app
from app.models import AgentStep, Proposal, Review

from .conftest import auth
from .test_routes import parse_sse


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def demo_llm(monkeypatch):
    monkeypatch.setenv("LLM_FAKE", "1")
    monkeypatch.setenv("LLM_FAKE_DELAY_MS", "0")
    assert fake_llm.install_from_env(is_production=False)
    yield
    llm.set_client_factory(None)


def test_refused_in_production(monkeypatch):
    monkeypatch.setenv("LLM_FAKE", "1")
    assert fake_llm.install_from_env(is_production=True) is False
    assert llm._factory_override is None


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("LLM_FAKE", raising=False)
    assert fake_llm.install_from_env(is_production=False) is False


def test_health_reports_fake_model(client, demo_llm):
    body = client.get("/api/health").json()
    assert body["llm_fake"] is True and "byok" in body and "llm_configured" not in body


def test_mentor_delegates_to_scope_and_proposes(client, session, project, student, demo_llm):
    res = client.post(
        f"/api/projects/{project.id}/chat", json={"message": "Please refine our scope"}, headers=auth(student)
    )
    events = parse_sse(res.text)
    started = [d for n, d in events if n == "run_started"]
    assert [d["agent"] for d in started] == ["mentor", "scope"]
    mentor_id, scope_id = started[0]["run_id"], started[1]["run_id"]
    assert all("run_id" in d and "agent" in d for _, d in events)
    delegate = next(d for n, d in events if n == "delegate")
    assert delegate["child_run_id"] == scope_id and delegate["run_id"] == mentor_id
    proposal = next(d for n, d in events if n == "proposal")
    assert proposal["kind"] == "scope" and proposal["run_id"] == scope_id
    calls = {d["step_id"]: d for n, d in events if n == "tool_call"}
    assert all(d["step_id"] in calls for n, d in events if n == "tool_result")
    finished = [d for n, d in events if n == "run_finished"]
    assert [(d["run_id"], d["status"]) for d in finished] == [(scope_id, "done"), (mentor_id, "done")]
    assert session.exec(select(Proposal)).one().status == "draft"


def test_planner_run_proposes_a_valid_plan(client, session, project, student, demo_llm):
    res = client.post(
        f"/api/projects/{project.id}/agents/planner/run", json={"task": "Plan it"}, headers=auth(student)
    )
    assert parse_sse(res.text)[-1][1]["status"] == "done"
    proposal = session.exec(select(Proposal).where(Proposal.kind == "plan")).one()
    accepted = client.post(
        f"/api/projects/{project.id}/proposals/{proposal.id}/accept", headers=auth(student)
    )
    assert accepted.status_code == 200, accepted.text
    assert len(accepted.json()["milestones"]) == 5


def test_reviewer_run_finishes_a_review(client, session, project, submission, student, demo_llm):
    res = client.post(
        f"/api/projects/{project.id}/submissions/{submission.id}/review", json={}, headers=auth(student)
    )
    events = parse_sse(res.text)
    assert events[-1][1]["status"] == "done"
    review = session.exec(select(Review)).one()
    session.refresh(review)
    assert review.status == "done" and review.run_id == events[0][1]["run_id"]
    assert len(review.items) == 3 and review.verdict == "Needs work"
    # The scripted reviewer searches the submission with find_evidence before it assesses.
    searches = session.exec(select(AgentStep).where(AgentStep.tool == "find_evidence")).all()
    assert searches and all(s.type in ("tool_call", "tool_result") for s in searches)


async def _no_commits(url, since):
    return 0


def test_fake_runs_cost_nothing_anywhere(client, session, project, student, faculty, demo_llm):
    """A scripted run calls no model: $0 and 0 tokens in the runs, the ledger, usage and faculty overview."""
    import asyncio

    from app.models import AgentRun, ModelCallLedger
    from app.services.checkin import run_checkin

    res = client.post(
        f"/api/projects/{project.id}/chat", json={"message": "Please refine our scope"}, headers=auth(student)
    )
    usage_events = [d for n, d in parse_sse(res.text) if n == "usage"]
    assert usage_events and all(d["cost_usd"] == 0 for d in usage_events)
    nudge = asyncio.run(run_checkin(session, project, commit_counter=_no_commits, user_id=student.id))
    assert nudge.data["source"] == "llm"  # the scripted model wrote it, and it is still free

    session.expire_all()
    runs = session.exec(select(AgentRun)).all()
    assert {r.trigger for r in runs} >= {"chat", "delegate", "checkin"}
    for r in runs:
        assert r.cost_usd == 0
        assert (r.input_tokens, r.output_tokens, r.cache_read_tokens, r.cache_write_tokens) == (0, 0, 0, 0)
    calls = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert calls and all(c.reserved_usd == 0 and c.actual_usd == 0 for c in calls)

    totals = client.get("/api/stats/usage", headers=auth(faculty)).json()["totals"]
    assert totals["runs"] == len(runs) and totals["cost_usd"] == 0
    assert totals["input_tokens"] == 0 and totals["output_tokens"] == 0
    row = client.get("/api/faculty/overview", headers=auth(faculty)).json()[0]
    assert row["runs_count"] == len(runs) and row["runs_cost_usd"] == 0
