from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.agents.tools import project as project_tools
from app.agents.tools import registry
from app.agents.tools.registry import ToolError, get_tool
from app.models import Milestone, Proposal, ScopeVersion

from .conftest import ctx_for

SCOPE = {
    "title": "Scope v1",
    "problem_statement": "Shoppers cannot tell which reviews are useful.",
    "objectives": ["Train a classifier with macro-F1 >= 0.85 by week 8", " "],
    "in_scope": ["English reviews"],
    "out_of_scope": ["Sarcasm detection"],
    "deliverables": ["Model", "Report"],
    "success_metrics": ["Macro-F1 >= 0.85"],
    "risks": [
        {"risk": "Label noise", "likelihood": "medium", "impact": "high", "mitigation": "Manual audit"}
    ],
    "feasibility_score": 78,
    "feasibility_notes": "Data is public.",
}

TASKS = [
    {"key": "M1", "title": "Literature review", "effort_hours": 16, "depends_on": []},
    {"key": "M2", "title": "Baseline", "effort_hours": 32, "depends_on": ["M1"]},
    {"key": "M3", "title": "Data cleaning", "effort_hours": 8, "depends_on": ["M1"]},
    {"key": "M4", "title": "Report", "effort_hours": 16, "depends_on": ["M2", "M3"]},
]


def test_only_proposal_tools_require_approval():
    approval = {t["name"] for t in registry.list_tools() if t["requires_approval"]}
    assert approval == {"propose_scope", "propose_plan"}


async def test_propose_scope_creates_draft_and_event(session, project):
    ctx = ctx_for(session, project, "scope")
    out = await get_tool("propose_scope").handler(ctx, dict(SCOPE))
    proposal = session.get(Proposal, out.output["proposal_id"])
    assert proposal.status == "draft" and proposal.kind == "scope"
    assert set(proposal.payload) == {
        "problem_statement",
        "objectives",
        "in_scope",
        "out_of_scope",
        "deliverables",
        "success_metrics",
        "risks",
        "feasibility_score",
        "feasibility_notes",
    }
    assert proposal.payload["objectives"] == ["Train a classifier with macro-F1 >= 0.85 by week 8"]
    assert ctx.events == [
        {"type": "proposal", "data": {"proposal_id": proposal.id, "kind": "scope", "title": "Scope v1"}}
    ]
    assert session.exec(select(ScopeVersion)).all() == []  # never written directly
    with pytest.raises(ToolError, match="feasibility_score"):
        await get_tool("propose_scope").handler(ctx, {**SCOPE, "feasibility_score": 101})


async def test_schedule_then_propose_plan(session, project, monkeypatch):
    monday = date(2027, 1, 4)
    monkeypatch.setattr(project_tools, "today", lambda: monday)
    from app.agents.tools import planning

    monkeypatch.setattr(planning, "today", lambda: monday)
    project.start_date, project.deadline = monday - timedelta(days=7), date(2027, 3, 1)
    session.add(project)
    session.commit()
    ctx = ctx_for(session, project, "planner")

    with pytest.raises(ToolError, match="schedule_milestones first"):
        await get_tool("propose_plan").handler(ctx, {"title": "t", "summary": "s", "milestones": []})

    sched = await get_tool("schedule_milestones").handler(ctx, {"tasks": TASKS, "buffer_pct": 0})
    # team of 2 x 10 h/week = 4 h/day
    assert sched.output["project_start"] == "2027-01-04"
    assert sched.output["critical_path"] == ["M1", "M2", "M4"]
    assert sched.output["fits_deadline"] is True
    assert "critical path M1-M2-M4" in sched.summary

    args = {
        "title": "Plan v1",
        "summary": "Four milestones.",
        "milestones": [
            {
                "key": "M2",
                "description": "Train TF-IDF baseline",
                "deliverables": ["notebook"],
                "checklist_item_ids": ["data"],
            },
        ],
    }
    out = await get_tool("propose_plan").handler(ctx, args)
    payload = session.get(Proposal, out.output["proposal_id"]).payload
    assert set(payload) == {"summary", "fits_deadline", "critical_path", "milestones"}
    m = {x["key"]: x for x in payload["milestones"]}
    assert list(m) == ["M1", "M2", "M3", "M4"]
    assert set(m["M2"]) == {
        "key",
        "title",
        "description",
        "deliverables",
        "depends_on",
        "effort_hours",
        "start_date",
        "due_date",
        "on_critical_path",
        "slack_days",
        "checklist_item_ids",
    }
    assert m["M2"]["description"] == "Train TF-IDF baseline" and m["M2"]["checklist_item_ids"] == ["data"]
    assert m["M1"]["start_date"] == "2027-01-04" and m["M1"]["due_date"] == "2027-01-07"
    assert m["M3"]["slack_days"] == 6 and m["M3"]["on_critical_path"] is False
    assert session.exec(select(Milestone)).all() == []  # never written directly
    assert ctx.events[-1]["type"] == "proposal"

    with pytest.raises(ToolError, match="not in the latest schedule"):
        await get_tool("propose_plan").handler(
            ctx, {**args, "milestones": [{**args["milestones"][0], "key": "M9"}]}
        )
    bad = {**args["milestones"][0], "checklist_item_ids": ["nope"]}
    with pytest.raises(ToolError, match="Unknown checklist item ids"):
        await get_tool("propose_plan").handler(ctx, {**args, "milestones": [bad]})


async def test_schedule_errors_become_tool_errors(session, project):
    ctx = ctx_for(session, project, "planner")
    cyclic = [
        {"key": "A", "title": "a", "effort_hours": 8, "depends_on": ["B"]},
        {"key": "B", "title": "b", "effort_hours": 8, "depends_on": ["A"]},
    ]
    with pytest.raises(ToolError, match="Dependency cycle"):
        await get_tool("schedule_milestones").handler(ctx, {"tasks": cyclic})
