"""Milestones of the accepted plan and their calendar export."""

import re

from fastapi import APIRouter, HTTPException, Response, status
from sqlmodel import select

from app.api.deps import ProjectDep, SessionDep, get_child_or_404
from app.models import Milestone, ProjectStatus, utcnow
from app.schemas import MilestoneOut, MilestoneUpdate
from app.services.ics import build_calendar
from app.services.proposals import advance_status

router = APIRouter(prefix="/api/projects/{project_id}", tags=["plan"])


def _ordered_milestones(session, project_id: int) -> list[Milestone]:
    query = select(Milestone).where(Milestone.project_id == project_id)
    return list(session.exec(query.order_by(Milestone.start_date, Milestone.due_date, Milestone.id)))


@router.get("/milestones", response_model=list[MilestoneOut])
def list_milestones(project: ProjectDep, session: SessionDep) -> list[Milestone]:
    return _ordered_milestones(session, project.id)


@router.patch("/milestones/{milestone_id}", response_model=MilestoneOut)
def update_milestone(
    project: ProjectDep, milestone_id: int, body: MilestoneUpdate, session: SessionDep
) -> Milestone:
    milestone = get_child_or_404(session, Milestone, milestone_id, project.id, "Milestone")
    changes = body.model_dump(exclude_unset=True)
    for field in ("title", "start_date", "due_date", "status", "effort_hours", "deliverables"):
        if field in changes and changes[field] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field} cannot be null")
    if "title" in changes:
        changes["title"] = changes["title"].strip()
        if not changes["title"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "title must not be blank")
    if changes.get("description") is None:
        changes.pop("description", None)
    start = changes.get("start_date", milestone.start_date)
    due = changes.get("due_date", milestone.due_date)
    if due < start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "due_date must not be before start_date")

    new_status = changes.get("status")
    if new_status is not None and new_status != milestone.status:
        milestone.completed_at = utcnow() if new_status == "done" else None
        advance_status(project, ProjectStatus.in_progress)  # work has started on the plan
        session.add(project)
    for field, value in changes.items():
        setattr(milestone, field, value)
    session.add(milestone)
    session.commit()
    session.refresh(milestone)
    return milestone


@router.get("/plan.ics", response_class=Response)
def plan_calendar(project: ProjectDep, session: SessionDep) -> Response:
    body = build_calendar(project, _ordered_milestones(session, project.id))
    slug = re.sub(r"[^a-z0-9]+", "-", project.title.lower()).strip("-") or f"project-{project.id}"
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{slug[:60]}-plan.ics"'},
    )
