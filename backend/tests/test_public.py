from datetime import UTC, datetime

import pytest

from app.agents.tools.registry import all_tools
from app.api import public
from app.models import AgentRun, AgentStep, Project, Role


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    public.clear_cache()
    monkeypatch.delenv("LLM_FAKE", raising=False)
    yield
    public.clear_cache()


def _project(session, owner_id: int, title: str) -> Project:
    project = Project(
        owner_id=owner_id,
        title=title,
        idea="x",
        start_date=datetime(2026, 9, 1).date(),
        deadline=datetime(2027, 3, 1).date(),
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def _dataset_run(
    session,
    project_id: int,
    names: list[tuple[str, int]],
    parent: int | None = None,
    cost_usd: float = 0.02,
) -> AgentRun:
    run = AgentRun(
        project_id=project_id,
        agent="datasets",
        status="done",
        finished_at=datetime.now(UTC),
        parent_run_id=parent,
        cost_usd=cost_usd,  # a real model answered (the scripted model records $0)
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    idx = 0
    for name, fit in names:
        call = AgentStep(
            run_id=run.id,
            idx=idx,
            type="tool_call",
            tool="save_dataset_candidate",
            payload={"input": {"name": name, "fit_score": fit}},
        )
        session.add(call)
        session.commit()
        session.refresh(call)
        session.add(
            AgentStep(
                run_id=run.id,
                idx=idx + 1,
                type="tool_result",
                tool="save_dataset_candidate",
                payload={"call_step_id": call.id, "ok": True},
            )
        )
        idx += 2
    session.commit()
    return run


def test_stats_are_counted_from_the_system(client):
    body = client.get("/api/public/stats").json()
    tools = all_tools()
    assert body["tools"] == len(tools) and body["approval_tools"] == sum(
        t.requires_approval for t in tools.values()
    )
    assert body["checklists"] >= 1 and body["checklist_items"] >= body["checklists"]
    assert body["runs_per_hour"] == 30
    assert body["tests"] is None or body["tests"] > 0


def test_stats_without_build_file(client, monkeypatch, tmp_path):
    monkeypatch.setattr(public, "BUILD_STATS", tmp_path / "missing.json")
    assert client.get("/api/public/stats").json()["tests"] is None


def test_agents_list_without_runs(client):
    body = client.get("/api/public/agents").json()
    assert body["count"] == 5 == len(body["agents"])
    assert [a["name"] for a in body["agents"]][0] == "Mentor"
    assert all(a["tagline"] and a["does"] and a["example"] is None for a in body["agents"])
    assert {a["key"] for a in body["agents"] if a["approval"]} == {"scope", "planner"}


def _demo_stack(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "seed_demo", True)


def test_example_only_from_demo_accounts(client, session, make_user, monkeypatch):
    _demo_stack(monkeypatch)
    demo = make_user("student@demo.edu", Role.student)
    other = make_user("someone@uni.edu", Role.student)
    _dataset_run(session, _project(session, other.id, "Private thesis").id, [("SecretSet", 77)])
    body = client.get("/api/public/agents").json()
    scout = next(a for a in body["agents"] if a["key"] == "datasets")
    assert scout["example"] is None, "another user's run must never appear on the public page"

    public.clear_cache()
    _dataset_run(
        session,
        _project(session, demo.id, "crop disease detection").id,
        [("PlantVillage", 92), ("PlantDoc", 84)],
    )
    body = client.get("/api/public/agents").json()
    scout = next(a for a in body["agents"] if a["key"] == "datasets")
    assert scout["example"] == (
        "Recent example: found PlantVillage and PlantDoc and scored their fit 92 and 84 out of 100."
    )
    assert "SecretSet" not in str(body) and "Private thesis" not in str(body)
    # The project's own title (free text anyone in the demo can type) is never shown.
    assert "crop disease detection" not in str(body)


def test_no_examples_without_demo_seeding(client, session, make_user, monkeypatch):
    # Production, or any stack without demo seeding: anyone could register a demo email, so no examples.
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "seed_demo", False)
    demo = make_user("student@demo.edu", Role.student)
    _dataset_run(session, _project(session, demo.id, "crop disease detection").id, [("PlantVillage", 92)])
    body = client.get("/api/public/agents").json()
    assert all(a["example"] is None for a in body["agents"])


def test_no_examples_while_the_scripted_model_runs(client, session, make_user, monkeypatch):
    demo = make_user("student@demo.edu", Role.student)
    _dataset_run(session, _project(session, demo.id, "crop disease detection").id, [("PlantVillage", 92)])
    monkeypatch.setenv("LLM_FAKE", "1")
    body = client.get("/api/public/agents").json()
    assert all(a["example"] is None for a in body["agents"])


def test_public_endpoints_need_no_login(client):
    assert client.get("/api/public/stats").status_code == 200
    assert client.get("/api/public/agents").status_code == 200


def test_no_example_from_a_run_that_cost_nothing(client, session, make_user, monkeypatch):
    """A run the scripted model answered (it records $0) never becomes a "Recent example", even on a demo stack
    that no longer runs the scripted model."""
    _demo_stack(monkeypatch)
    demo = make_user("student@demo.edu", Role.student)
    project = _project(session, demo.id, "crop disease detection")
    _dataset_run(session, project.id, [("CannedSet", 99)], cost_usd=0.0)
    body = client.get("/api/public/agents").json()
    assert all(a["example"] is None for a in body["agents"])
    assert "CannedSet" not in str(body)
