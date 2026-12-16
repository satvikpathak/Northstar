"""Project read tools (get_project_state, get_checklist) and the helpers the runtime and check-in share."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import Session, col, select

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, obj, tool
from app.ml.settings import get_ml_settings
from app.models import (
    Checklist,
    DatasetCandidate,
    Milestone,
    Paper,
    Project,
    Proposal,
    Review,
    ScopeVersion,
    Submission,
)


def today() -> date:
    """Today's date in UTC (timestamps are stored in UTC). Single place so tests can pin it."""
    return datetime.now(UTC).date()


def resolve_checklist(
    session: Session, project: Project | None, checklist_id: int | None = None
) -> Checklist | None:
    """Explicit id, else the project's checklist, else the default checklist, else the first one."""
    for candidate in (checklist_id, project.checklist_id if project else None):
        if candidate is not None:
            found = session.get(Checklist, candidate)
            if found is not None:
                return found
    default = session.exec(select(Checklist).where(Checklist.is_default == True)).first()  # noqa: E712
    return default or session.exec(select(Checklist).order_by(col(Checklist.id))).first()


def applicable_items(checklist: Checklist, stage: str | None) -> list[dict[str, Any]]:
    """Checklist items that apply to a submission at ``stage`` (all items when the stage is any/unknown)."""
    if not stage or stage == "any":
        return list(checklist.items)
    return [i for i in checklist.items if i.get("stage", "any") in ("any", stage)]


def latest_scope(session: Session, project_id: int) -> ScopeVersion | None:
    """The project's current scope: the accepted version (only one is ever accepted, and re-accepting an
    older version makes it the current one), else the newest draft when none is accepted. Same rule as
    ``app.api.projects.current_scope``."""
    versions = session.exec(
        select(ScopeVersion)
        .where(ScopeVersion.project_id == project_id)
        .order_by(col(ScopeVersion.version).desc())
    ).all()
    accepted = [v for v in versions if v.accepted]
    return (accepted or versions or [None])[0]


def project_state(session: Session, project: Project, on: date | None = None) -> dict[str, Any]:
    """A compact, JSON-safe picture of the project that every agent can reason over."""
    now = on or today()
    total_days = max((project.deadline - project.start_date).days, 1)
    elapsed = min(max((now - project.start_date).days, 0), total_days)
    pid = project.id
    assert pid is not None

    scope = latest_scope(session, pid)
    milestones = session.exec(
        select(Milestone).where(Milestone.project_id == pid).order_by(col(Milestone.start_date))
    ).all()
    datasets = session.exec(
        select(DatasetCandidate).where(DatasetCandidate.project_id == pid).order_by(col(DatasetCandidate.id))
    ).all()
    papers = session.exec(select(Paper).where(Paper.project_id == pid).order_by(col(Paper.id))).all()
    review = session.exec(
        select(Review)
        .where(Review.project_id == pid, Review.status == "done")
        .order_by(col(Review.created_at).desc(), col(Review.id).desc())
    ).first()
    submissions = session.exec(
        select(Submission).where(Submission.project_id == pid).order_by(col(Submission.id).desc()).limit(5)
    ).all()
    proposals = session.exec(
        select(Proposal)
        .where(Proposal.project_id == pid, Proposal.status == "draft")
        .order_by(col(Proposal.id))
    ).all()
    checklist = resolve_checklist(session, project)

    total_effort = sum(m.effort_hours for m in milestones) or 0
    done_effort = sum(m.effort_hours for m in milestones if m.status == "done")
    overdue = [m for m in milestones if m.status != "done" and m.due_date < now]

    return {
        "today": now.isoformat(),
        "project": {
            "id": project.id,
            "title": project.title,
            "idea": project.idea[:3000],
            "course": project.course,
            "domain": project.domain,
            "team_size": project.team_size,
            "weekly_hours_per_person": project.weekly_hours,
            "start_date": project.start_date.isoformat(),
            "deadline": project.deadline.isoformat(),
            "status": project.status.value if hasattr(project.status, "value") else project.status,
            "health": project.health.value if hasattr(project.health, "value") else project.health,
            "github_url": project.github_url,
        },
        "days_left": (project.deadline - now).days,
        "timeline_elapsed_pct": round(100 * elapsed / total_days),
        "scope": None
        if scope is None
        else {
            "version": scope.version,
            "accepted": scope.accepted,
            "problem_statement": scope.problem_statement,
            "objectives": scope.objectives,
            "in_scope": scope.in_scope,
            "out_of_scope": scope.out_of_scope,
            "deliverables": scope.deliverables,
            "success_metrics": scope.success_metrics,
            "risks": scope.risks,
            "feasibility_score": scope.feasibility_score,
        },
        "milestones": [
            {
                "key": m.key,
                "title": m.title,
                "status": m.status,
                "start_date": m.start_date.isoformat(),
                "due_date": m.due_date.isoformat(),
                "effort_hours": m.effort_hours,
                "depends_on": m.depends_on,
                "on_critical_path": m.on_critical_path,
                "overdue": m.status != "done" and m.due_date < now,
            }
            for m in milestones
        ],
        "milestone_summary": {
            "total": len(milestones),
            "done": sum(1 for m in milestones if m.status == "done"),
            "overdue": len(overdue),
            "effort_done_pct": round(100 * done_effort / total_effort) if total_effort else 0,
        },
        "datasets": [
            {
                "name": d.name,
                "url": d.url,
                "source": d.source,
                "license": d.license,
                "status": d.status,
                "link_ok": d.link_ok,
            }
            for d in datasets[:25]
        ],
        "papers": [{"title": p.title, "year": p.year, "url": p.url} for p in papers[:25]],
        "latest_review": None
        if review is None
        else {
            "id": review.id,
            "overall_score": review.overall_score,
            "verdict": review.verdict,
            "schedule_status": review.schedule_status,
            "next_actions": review.next_actions,
            "created_at": review.created_at.isoformat(),
        },
        "recent_submissions": [
            {
                "id": s.id,
                "kind": s.kind,
                "title": s.title,
                "stage": s.stage,
                "created_at": s.created_at.isoformat(),
            }
            for s in submissions
        ],
        "pending_proposals": [{"id": p.id, "kind": p.kind, "title": p.title} for p in proposals],
        "checklist": None if checklist is None else {"id": checklist.id, "name": checklist.name},
    }


@tool(
    "get_project_state",
    "Read the current state of the student project: idea, team, dates and days left, the latest scope, "
    "milestones (with overdue flags), saved datasets and papers, the latest review, recent submissions and "
    "proposals waiting for the team's approval. Call this first whenever you need facts about the project.",
    obj({}),
)
async def get_project_state(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    project = ctx.require_project()
    state = project_state(ctx.session, project)
    summary = (
        f"{state['days_left']} days left, {state['milestone_summary']['done']}/"
        f"{state['milestone_summary']['total']} milestones done"
    )
    return ToolOutput(state, summary)


@tool(
    "get_checklist",
    "Read the review checklist (rubric) that applies to this project: every item's id, title, description, "
    "stage, weight and what evidence counts. Items marked applicable=false do not apply to the submission's "
    "stage and should be assessed as na.",
    obj({}),
)
async def get_checklist(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    checklist = resolve_checklist(ctx.session, ctx.project, ctx.extra.get("checklist_id"))
    if checklist is None:
        raise ToolError("No checklist is configured. Ask faculty to create one under Admin -> Checklists.")
    stage = None
    if ctx.extra.get("submission_id"):
        submission = ctx.session.get(Submission, ctx.extra["submission_id"])
        stage = submission.stage if submission else None
    applicable_ids = {i.get("id") for i in applicable_items(checklist, stage)}
    items = [{**item, "applicable": item.get("id") in applicable_ids} for item in checklist.items]
    prior_note = None
    if ctx.extra.get("submission_id") and get_ml_settings().prior_in_checklist:
        from app.agents.tools.evidence import priors_for  # local import: evidence imports this module
        from app.ml.warmup import model_status

        priors = await priors_for(ctx, checklist)
        for item in items:
            if item.get("id") in priors:
                item["ml_prior"] = priors[item["id"]]
        if not priors and model_status() != "ready":
            prior_note = "No ml_prior this time: the embedding model is still loading (or failed to load)."
    output = {
        "id": checklist.id,
        "name": checklist.name,
        "description": checklist.description,
        "submission_stage": stage or "any",
        "items": items,
    }
    if prior_note:
        output["ml_prior_note"] = prior_note
    return ToolOutput(output, f"{checklist.name}: {len(applicable_ids)}/{len(items)} items apply")
