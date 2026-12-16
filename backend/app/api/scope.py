"""Scope versions: history, user edits and choosing the accepted version."""

from fastapi import APIRouter, BackgroundTasks, status
from sqlmodel import col, select

from app.api.deps import ProjectDep, SessionDep, get_child_or_404
from app.ml.refresh import refresh_project_ml
from app.models import ScopeVersion
from app.schemas import ScopeIn, ScopeOut
from app.services.proposals import mark_scope_accepted, save_scope_version

router = APIRouter(prefix="/api/projects/{project_id}/scope", tags=["scope"])


@router.get("", response_model=list[ScopeOut])
def list_scope_versions(project: ProjectDep, session: SessionDep) -> list[ScopeVersion]:
    return list(
        session.exec(
            select(ScopeVersion)
            .where(ScopeVersion.project_id == project.id)
            .order_by(col(ScopeVersion.version).desc(), col(ScopeVersion.id).desc())
        )
    )


@router.post("", response_model=ScopeOut, status_code=status.HTTP_201_CREATED)
def create_scope_version(
    project: ProjectDep, body: ScopeIn, session: SessionDep, background: BackgroundTasks
) -> ScopeVersion:
    """A scope written or edited by the team: stored as a new version and accepted straight away."""
    scope = save_scope_version(session, project, body, created_by="user")
    session.commit()
    session.refresh(scope)
    background.add_task(refresh_project_ml, project.id)  # the accepted scope is part of the project text
    return scope


@router.post("/{version_id}/accept", response_model=ScopeOut)
def accept_scope_version(
    project: ProjectDep, version_id: int, session: SessionDep, background: BackgroundTasks
) -> ScopeVersion:
    scope = get_child_or_404(session, ScopeVersion, version_id, project.id, "Scope version")
    mark_scope_accepted(session, project, scope)
    session.commit()
    session.refresh(scope)
    background.add_task(refresh_project_ml, project.id)
    return scope
