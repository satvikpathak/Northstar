"""Applying agent proposals (and the scope/plan writes they share with the user-edit endpoints).

Agents never write scope or plan data directly: their tools create a `Proposal` in `draft` state. When the
student accepts it (optionally with an edited payload) `apply_proposal` validates the payload and writes it.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import delete, func, update
from sqlmodel import Session, col, select

from app.models import Milestone, Project, ProjectStatus, Proposal, ScopeVersion, Submission, User, utcnow
from app.schemas import PlanPayload, ScopeIn, ScopePayload

# Project status only moves forward when scope or plan data is applied (accepting a new scope on a project
# that is already in progress must not send it back to "scoped").
STATUS_ORDER = list(ProjectStatus)


def advance_status(project: Project, target: ProjectStatus) -> None:
    if STATUS_ORDER.index(project.status) < STATUS_ORDER.index(target):
        project.status = target
    project.updated_at = utcnow()


def mark_scope_accepted(session: Session, project: Project, scope: ScopeVersion) -> None:
    """Make `scope` the single accepted version of the project."""
    session.exec(
        update(ScopeVersion)
        .where(col(ScopeVersion.project_id) == project.id, col(ScopeVersion.id) != scope.id)
        .values(accepted=False)
    )
    scope.accepted = True
    session.add(scope)
    advance_status(project, ProjectStatus.scoped)
    session.add(project)


def save_scope_version(session: Session, project: Project, data: ScopeIn, created_by: str) -> ScopeVersion:
    """Store a new accepted scope version (numbered after the latest). The caller commits."""
    latest = session.exec(
        select(func.max(ScopeVersion.version)).where(ScopeVersion.project_id == project.id)
    ).one()
    scope = ScopeVersion(
        project_id=project.id,
        version=(latest or 0) + 1,
        created_by=created_by,
        **data.model_dump(mode="json"),
    )
    session.add(scope)
    session.flush()
    mark_scope_accepted(session, project, scope)
    return scope


def validation_422(exc: ValidationError) -> HTTPException:
    """A 422 whose detail has the same shape as FastAPI's own request validation errors."""
    errors = exc.errors(include_url=False, include_context=False, include_input=False)
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=errors)


def replace_plan(session: Session, project: Project, plan: PlanPayload) -> list[Milestone]:
    """Replace the project's milestones with the plan's. The caller commits.

    Progress is kept where a milestone survives the re-plan (same key and same title), and submissions
    linked to an old milestone are re-linked to the new milestone with the same key (or unlinked), so
    replacing a plan never breaks the submission -> milestone foreign key.
    """
    old = list(session.exec(select(Milestone).where(Milestone.project_id == project.id)))
    old_by_key = {m.key: m for m in old}
    critical = set(plan.critical_path)

    new_rows: list[Milestone] = []
    for spec in plan.milestones:
        row = Milestone(project_id=project.id, **spec.model_dump())
        row.on_critical_path = spec.on_critical_path or spec.key in critical
        previous = old_by_key.get(spec.key)
        if previous is not None and previous.title.strip().lower() == spec.title.strip().lower():
            row.status, row.completed_at = previous.status, previous.completed_at
        new_rows.append(row)
    session.add_all(new_rows)
    session.flush()  # new ids for re-linking

    new_by_key = {m.key: m.id for m in new_rows}
    for m in old:
        session.exec(
            update(Submission)
            .where(col(Submission.milestone_id) == m.id)
            .values(milestone_id=new_by_key.get(m.key))
        )
    if old:
        session.exec(delete(Milestone).where(col(Milestone.id).in_([m.id for m in old])))
    advance_status(project, ProjectStatus.planned)
    session.add(project)
    return sorted(new_rows, key=lambda m: (m.start_date, m.due_date, m.id))


PAYLOAD_MODELS: dict[str, type[ScopePayload] | type[PlanPayload]] = {
    "scope": ScopePayload,
    "plan": PlanPayload,
}


def _claim(session: Session, proposal: Proposal, new_status: str) -> None:
    """Atomically move a draft proposal to `new_status` (409 if someone decided it first).

    The conditional UPDATE takes a row lock until commit, so of two concurrent accepts or an accept racing
    a reject only one can win; the other sees no draft row and gets 409.
    """
    claimed = session.exec(
        update(Proposal)
        .where(col(Proposal.id) == proposal.id, col(Proposal.status) == "draft")
        .values(status=new_status)
    )
    if claimed.rowcount != 1:
        session.rollback()
        session.refresh(proposal)
        raise HTTPException(status.HTTP_409_CONFLICT, f"Proposal is already {proposal.status}")


def apply_proposal(
    session: Session, proposal: Proposal, user: User, payload_override: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Validate and apply a draft proposal, then mark it accepted. Commits on success.

    `payload_override` is the student's edited version of the payload; when given it is what gets
    validated, applied and stored on the proposal. Raises 409 if the proposal is not a draft and 422 if the
    kind is unknown or the payload is invalid (nothing is written in either case).

    Returns `{"proposal", "scope"}` for scope proposals and `{"proposal", "milestones"}` for plans.
    """
    if proposal.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Proposal is already {proposal.status}")
    model = PAYLOAD_MODELS.get(proposal.kind)
    if model is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unsupported proposal kind '{proposal.kind}'"
        )
    raw = proposal.payload if payload_override is None else payload_override
    try:
        # The student's edited payload is user input: unknown keys are refused (mass assignment).
        payload = model.model_validate(raw, extra="forbid" if payload_override is not None else None)
    except ValidationError as exc:
        raise validation_422(exc) from None

    project = session.get(Project, proposal.project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    _claim(session, proposal, "accepted")  # rolled back with everything else if applying fails

    result: dict[str, Any] = {}
    if isinstance(payload, PlanPayload):
        result["milestones"] = replace_plan(session, project, payload)
    else:
        result["scope"] = save_scope_version(session, project, payload, created_by="agent")

    proposal.payload = payload.model_dump(mode="json")
    proposal.status = "accepted"
    proposal.decided_by = user.id
    proposal.decided_at = utcnow()
    session.add(proposal)
    session.commit()
    for obj in [proposal, *result.get("milestones", []), *([result["scope"]] if "scope" in result else [])]:
        session.refresh(obj)
    result["proposal"] = proposal
    return result


def reject_proposal(session: Session, proposal: Proposal, user: User) -> Proposal:
    if proposal.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Proposal is already {proposal.status}")
    _claim(session, proposal, "rejected")
    proposal.status = "rejected"
    proposal.decided_by = user.id
    proposal.decided_at = utcnow()
    session.add(proposal)
    session.commit()
    session.refresh(proposal)
    return proposal
