"""Applying agent proposals (and the scope/plan writes they share with the user-edit endpoints).

Agents never write scope or plan data directly: their tools create a `Proposal` in `draft` state. When the
student accepts it (optionally with an edited payload) `apply_proposal` validates the payload and writes it.
"""

from __future__ import annotations

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import func, update
from sqlmodel import Session, col, select

from app.models import Project, ProjectStatus, ScopeVersion, utcnow
from app.schemas import ScopeIn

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
