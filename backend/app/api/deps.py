"""Shared FastAPI dependencies and small helpers for the REST routers."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlmodel import Session, SQLModel

from app.auth import get_current_user, get_project_for_user, require_role
from app.db import get_session
from app.models import Project, Role, User

SessionDep = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
StaffUser = Annotated[User, Depends(require_role(Role.faculty, Role.admin))]
AdminUser = Annotated[User, Depends(require_role(Role.admin))]


def _project_for_request(project_id: int, session: SessionDep, user: CurrentUser) -> Project:
    return get_project_for_user(project_id, session, user)


# A project the current user may see (404 otherwise, so other teams' projects are never revealed).
ProjectDep = Annotated[Project, Depends(_project_for_request)]


def get_child_or_404[T: SQLModel](
    session: Session, model: type[T], obj_id: int, project_id: int, label: str
) -> T:
    """Load a row that belongs to a project; a row from another project is reported as missing."""
    obj = session.get(model, obj_id)
    if obj is None or getattr(obj, "project_id", None) != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return obj
