"""Scope and plan tools. propose_* never write final data: they create a draft Proposal for the team."""

from __future__ import annotations

import math
from typing import Any

from app.agents.tools.project import resolve_checklist, today
from app.agents.tools.registry import (
    ToolContext,
    ToolError,
    ToolOutput,
    array,
    integer,
    number,
    obj,
    string,
    tool,
)
from app.config import get_settings
from app.models import Proposal
from app.services.scheduler_cpm import PlanTask, ScheduleError, schedule

LEVELS = ["low", "medium", "high"]


def _create_proposal(ctx: ToolContext, kind: str, title: str, payload: dict[str, Any]) -> Proposal:
    project = ctx.require_project()
    proposal = Proposal(
        project_id=project.id, run_id=ctx.run_id, kind=kind, title=title.strip()[:200], payload=payload
    )
    ctx.session.add(proposal)
    ctx.session.commit()
    ctx.session.refresh(proposal)
    ctx.emit("proposal", {"proposal_id": proposal.id, "kind": kind, "title": proposal.title})
    return proposal


def _clean_list(values: list[str]) -> list[str]:
    return [v.strip() for v in values if v and v.strip()]


@tool(
    "propose_scope",
    "Propose a refined project scope for the team to accept, edit or reject. This does NOT change the "
    "project; it creates a draft proposal. Use SMART objectives, explicit in/out of scope lists, measurable "
    "success metrics and concrete risks with mitigations.",
    obj(
        {
            "title": string("Short proposal title, e.g. 'Scope v2: narrower, review-level sentiment'."),
            "problem_statement": string("2-4 sentences: who has the problem, what it is, why it matters."),
            "objectives": array(string("A SMART objective."), "3-5 objectives."),
            "in_scope": array(string("Included item."), "What the project will do."),
            "out_of_scope": array(string("Excluded item."), "What it explicitly will not do."),
            "deliverables": array(string("A deliverable."), "Concrete artefacts to hand in."),
            "success_metrics": array(string("A metric with a target."), "How success is measured."),
            "risks": array(
                obj(
                    {
                        "risk": string("The risk."),
                        "likelihood": string("Likelihood.", LEVELS),
                        "impact": string("Impact.", LEVELS),
                        "mitigation": string("Mitigation."),
                    }
                ),
                "Main risks.",
            ),
            "feasibility_score": integer("0-100 for this team, time and data."),
            "feasibility_notes": string("Why that score; what would raise it."),
        }
    ),
    requires_approval=True,
)
async def propose_scope(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    score = int(args["feasibility_score"])
    if not 0 <= score <= 100:
        raise ToolError("feasibility_score must be between 0 and 100")
    if not args["problem_statement"].strip():
        raise ToolError("problem_statement must not be empty")
    if not _clean_list(args["objectives"]):
        raise ToolError("give at least one objective")
    payload = {
        "problem_statement": args["problem_statement"].strip(),
        "objectives": _clean_list(args["objectives"]),
        "in_scope": _clean_list(args["in_scope"]),
        "out_of_scope": _clean_list(args["out_of_scope"]),
        "deliverables": _clean_list(args["deliverables"]),
        "success_metrics": _clean_list(args["success_metrics"]),
        "risks": [
            {
                k: r[k].strip() if isinstance(r[k], str) else r[k]
                for k in ("risk", "likelihood", "impact", "mitigation")
            }
            for r in args["risks"]
        ],
        "feasibility_score": score,
        "feasibility_notes": args["feasibility_notes"].strip(),
    }
    proposal = _create_proposal(ctx, "scope", args["title"], payload)
    return ToolOutput(
        {
            "proposal_id": proposal.id,
            "status": "draft",
            "message": "Waiting for the team to accept, edit or reject.",
        },
        f"scope proposal #{proposal.id}",
    )


@tool(
    "schedule_milestones",
    "Schedule a work breakdown with the deterministic Critical Path Method scheduler. Give tasks with keys, "
    "effort in person-hours and dependencies; the system computes working-day dates from the team size, "
    "weekly hours and deadline, plus slack, the critical path and whether it fits the deadline. Re-run with "
    "an adjusted breakdown if it does not fit. propose_plan uses the most recent schedule.",
    obj(
        {
            "tasks": array(
                obj(
                    {
                        "key": string("Short unique key, e.g. M1."),
                        "title": string("Milestone title."),
                        "effort_hours": number("Total person-hours of work."),
                        "depends_on": array(string("Key of a prerequisite."), "Prerequisite keys."),
                    }
                ),
                "The work breakdown (4-10 milestones is typical).",
            ),
            "buffer_pct": number(
                f"Contingency added to every task, 0-100 (default {get_settings().planner_buffer_pct:g})."
            ),
        },
        required=["tasks"],
    ),
)
async def schedule_milestones(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    project = ctx.require_project()
    default_buffer = get_settings().planner_buffer_pct
    buffer_pct = float(args["buffer_pct"]) if args.get("buffer_pct") is not None else default_buffer
    tasks = [
        PlanTask(
            t["key"].strip(),
            t["title"].strip(),
            float(t["effort_hours"]),
            tuple(d.strip() for d in t["depends_on"]),
        )
        for t in args["tasks"]
    ]
    start = max(project.start_date, today())
    try:
        result = schedule(
            tasks,
            team_size=project.team_size,
            weekly_hours=project.weekly_hours,
            start_date=start,
            deadline=project.deadline,
            buffer_pct=buffer_pct,
        )
    except ScheduleError as exc:
        raise ToolError(str(exc)) from exc
    data = result.to_dict()
    ctx.state["schedule"] = data
    if result.fits_deadline:
        fit = "fits the deadline"
    elif not result.finishes_before_deadline:
        fit = f"overruns the deadline by {result.overrun_days} days"
    else:
        fit = f"needs {result.required_hours:.0f} h but the team has {result.capacity_hours:.0f} h"
    path = "-".join(result.critical_path)
    summary = f"{len(tasks)} tasks, finishes {data['project_finish']}, {fit}; critical path {path}"
    return ToolOutput(data, summary)


@tool(
    "propose_plan",
    "Propose the most recently scheduled plan (from schedule_milestones) to the team for approval. Dates, "
    "dependencies, effort, slack and the critical path come from the scheduler; you add the summary and, per "
    "milestone, a description, deliverables and the checklist item ids it addresses. Creates a draft "
    "proposal; it does NOT change the project's milestones.",
    obj(
        {
            "title": string("Short proposal title, e.g. 'Plan v1: 7 milestones to 12 May'."),
            "summary": string("3-5 sentences: the shape of the plan, the critical path and the main risk."),
            "milestones": array(
                obj(
                    {
                        "key": string("A key from the schedule."),
                        "description": string("What is done in this milestone."),
                        "deliverables": array(string("A deliverable."), "Concrete outputs."),
                        "checklist_item_ids": array(string("Checklist item id."), "Rubric items addressed."),
                    }
                ),
                "Details for each scheduled milestone.",
            ),
        }
    ),
    requires_approval=True,
)
async def propose_plan(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    scheduled = ctx.state.get("schedule")
    if not scheduled:
        raise ToolError("Run schedule_milestones first; the plan's dates must come from the scheduler.")
    by_key = {t["key"]: t for t in scheduled["tasks"]}
    details = {m["key"].strip(): m for m in args["milestones"]}
    unknown = [k for k in details if k not in by_key]
    if unknown:
        raise ToolError(f"These keys are not in the latest schedule: {', '.join(unknown)}")
    checklist = resolve_checklist(ctx.session, ctx.project)
    valid_items = {i["id"] for i in checklist.items} if checklist else set()
    milestones = []
    for task in scheduled["tasks"]:
        detail = details.get(task["key"], {})
        item_ids = _clean_list(detail.get("checklist_item_ids", []))
        bad = [i for i in item_ids if i not in valid_items]
        if bad:
            raise ToolError(f"Unknown checklist item ids for {task['key']}: {', '.join(bad)}")
        milestones.append(
            {
                "key": task["key"],
                "title": task["title"],
                "description": (detail.get("description") or "").strip(),
                "deliverables": _clean_list(detail.get("deliverables", [])),
                "depends_on": task["depends_on"],
                "effort_hours": math.ceil(task["effort_hours"]),
                "start_date": task["start_date"],
                "due_date": task["due_date"],
                "on_critical_path": task["on_critical_path"],
                "slack_days": task["slack_days"],
                "checklist_item_ids": item_ids,
            }
        )
    payload = {
        "summary": args["summary"].strip(),
        "fits_deadline": scheduled["fits_deadline"],
        "critical_path": scheduled["critical_path"],
        "milestones": milestones,
    }
    proposal = _create_proposal(ctx, "plan", args["title"], payload)
    return ToolOutput(
        {
            "proposal_id": proposal.id,
            "status": "draft",
            "fits_deadline": payload["fits_deadline"],
            "message": "Waiting for the team to accept, edit or reject.",
        },
        f"plan proposal #{proposal.id} ({len(milestones)} milestones)",
    )
