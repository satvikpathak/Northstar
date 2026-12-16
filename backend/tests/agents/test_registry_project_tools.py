from datetime import date, timedelta

from app.agents.tools import registry
from app.agents.tools.registry import ToolContext, validate_input
from app.models import Milestone, Proposal, Review, ScopeVersion


def _walk_objects(schema, path="input"):
    if schema.get("type") == "object":
        yield path, schema
        for key, sub in schema.get("properties", {}).items():
            yield from _walk_objects(sub, f"{path}.{key}")
    if schema.get("type") == "array":
        yield from _walk_objects(schema["items"], f"{path}[]")


def test_every_tool_schema_is_strict():
    tools = registry.all_tools()
    for spec in tools.values():
        definition = spec.definition()
        assert definition["strict"] is True
        for path, schema in _walk_objects(spec.input_schema):
            assert schema.get("additionalProperties") is False, f"{spec.name} {path}"
            assert "required" in schema, f"{spec.name} {path}"
            assert set(schema["required"]) <= set(schema["properties"]), f"{spec.name} {path}"


def test_list_tools_and_definitions_are_sorted_and_filtered():
    names = [t["name"] for t in registry.list_tools()]
    assert names == sorted(names)
    defs = registry.tool_definitions(["get_project_state", "nope", "get_checklist", "get_project_state"])
    assert [d["name"] for d in defs] == ["get_checklist", "get_project_state"]


def test_validate_input():
    schema = registry.obj(
        {
            "name": registry.string("n"),
            "kind": registry.string("k", ["a", "b"]),
            "n": registry.integer("i"),
            "tags": registry.array(registry.string("t"), "tags"),
            "ok": registry.boolean("b"),
        },
        required=["name"],
    )
    assert validate_input(schema, {"name": "x", "kind": "a", "n": 2, "tags": ["q"], "ok": True}) == []
    assert validate_input(schema, {"name": "x", "n": 2.0}) == []
    errors = validate_input(schema, {"kind": "z", "n": True, "tags": [1], "extra": 1})
    assert "input.name is required" in errors
    assert "input.extra is not allowed" in errors
    assert any("kind must be one of" in e for e in errors)
    assert "input.n must be of type integer" in errors
    assert "input.tags[0] must be of type string" in errors
    assert validate_input(schema, "nope") == ["input must be of type object"]


async def test_get_project_state(session, project, submission):
    session.add(ScopeVersion(project_id=project.id, version=1, problem_statement="old", accepted=True))
    session.add(ScopeVersion(project_id=project.id, version=2, problem_statement="draft", accepted=False))
    today = date.today()
    session.add(
        Milestone(
            project_id=project.id,
            key="M1",
            title="Lit review",
            effort_hours=10,
            status="done",
            start_date=today - timedelta(days=10),
            due_date=today - timedelta(days=5),
        )
    )
    session.add(
        Milestone(
            project_id=project.id,
            key="M2",
            title="Baseline",
            effort_hours=30,
            start_date=today - timedelta(days=4),
            due_date=today - timedelta(days=1),
        )
    )
    session.add(
        Review(
            project_id=project.id,
            submission_id=submission.id,
            checklist_id=project.checklist_id or 1,
            status="done",
            overall_score=72.5,
            verdict="Needs work",
        )
    )
    session.add(Proposal(project_id=project.id, kind="plan", title="Plan v1"))
    session.commit()

    ctx = ToolContext(session=session, project=project, run_id=None, agent="mentor")
    out = await registry.get_tool("get_project_state").handler(ctx, {})
    state = out.output
    assert state["days_left"] == 70
    assert state["scope"]["problem_statement"] == "old"  # accepted beats newer draft
    assert state["milestone_summary"] == {"total": 2, "done": 1, "overdue": 1, "effort_done_pct": 25}
    assert [m["overdue"] for m in state["milestones"]] == [False, True]
    assert state["latest_review"]["overall_score"] == 72.5
    assert state["pending_proposals"][0]["title"] == "Plan v1"
    assert state["recent_submissions"][0]["id"] == submission.id
    assert "70 days left" in out.summary


async def test_get_checklist_marks_applicable_items(session, project, submission):
    ctx = ToolContext(
        session=session,
        project=project,
        run_id=None,
        agent="reviewer",
        extra={"submission_id": submission.id},
    )
    out = await registry.get_tool("get_checklist").handler(ctx, {})
    flags = {i["id"]: i["applicable"] for i in out.output["items"]}
    assert flags == {"problem": True, "data": True, "tests": False}
    assert out.output["submission_stage"] == "proposal"
