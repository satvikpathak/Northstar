"""Shared FastAPI dependencies and small helpers for the REST routers."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlmodel import Session, SQLModel

from app.auth import get_current_user, get_project_for_user, require_role
from app.config import get_settings
from app.db import engine, get_session
from app.models import Project, Role, User
from app.services import public_demo
from app.services.rate_limit import client_ip, enforce

SessionDep = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
StaffUser = Annotated[User, Depends(require_role(Role.faculty, Role.admin))]
AdminUser = Annotated[User, Depends(require_role(Role.admin))]


def _project_for_request(project_id: int, session: SessionDep, user: CurrentUser) -> Project:
    return get_project_for_user(project_id, session, user)


# A project the current user may see (404 otherwise, so other teams' projects are never revealed).
ProjectDep = Annotated[Project, Depends(_project_for_request)]


def limit_ml_by_user(request: Request, user: CurrentUser) -> None:
    """Per-user budget for the endpoints that run the local models: local_model_rate_limit_user requests per
    local_model_rate_window_s (app/config.py), then 429 with Retry-After. Counted in its own session, so the
    endpoint's session is untouched."""
    s = get_settings()
    with Session(engine) as session:
        limit, window = s.local_model_rate_limit_user, s.local_model_rate_window_s
        # Every demo visitor shares the demo accounts, so they are counted per client IP instead.
        ident = f"ip:{client_ip(request)}" if public_demo.is_demo_user(user) else str(user.id)
        enforce(session, [("ml-user", ident, limit, window)])


# Add to a route as dependencies=[MLRateLimit].
MLRateLimit = Depends(limit_ml_by_user)


def get_child_or_404[T: SQLModel](
    session: Session, model: type[T], obj_id: int, project_id: int, label: str
) -> T:
    """Load a row that belongs to a project; a row from another project is reported as missing."""
    obj = session.get(model, obj_id)
    if obj is None or getattr(obj, "project_id", None) != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return obj
