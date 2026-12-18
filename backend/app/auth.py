"""Password hashing, JWT tokens and the request dependencies every router uses.

Called by: app.api.deps (current user), app.api.auth, app.api.account, app.api.agents_routes,
    app.api.submissions, app.cli, app.seeds.demo.
Calls: app.config (JWT secret, expiry), app.db, app.models.
"""

from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlmodel import Session, select

from app.config import get_settings
from app.db import get_session
from app.models import Project, ProjectMember, Role, User
from app.services import public_demo

_bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_token(user: User) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "role": user.role.value,
        "iat": now,
        "exp": now + timedelta(hours=settings.jwt_expiry_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: Session = Depends(get_session),
) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    if creds is None:
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, get_settings().jwt_secret, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized from None
    user = session.get(User, user_id)
    if user is None:
        raise unauthorized
    if public_demo.is_demo_user(user) and not public_demo.write_allowed(request.method, request.url.path):
        # The public demo is read-only: one place refuses every write, whatever route it reaches.
        raise HTTPException(status.HTTP_403_FORBIDDEN, public_demo.READ_ONLY_MESSAGE)
    if not public_demo.is_demo_user(user) and public_demo.writes_to_demo_project(
        session, request.method, request.url.path
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, public_demo.READ_ONLY_PROJECT_MESSAGE)
    if public_demo.is_demo_user(user) and request.url.path.startswith("/api/admin/"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, public_demo.ADMIN_ONLY_MESSAGE)
    return user


def require_role(*roles: Role):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return user

    return checker


def can_access_project(session: Session, user: User, project: Project) -> bool:
    if public_demo.is_demo_user(user):  # demo accounts see demo projects only, also as faculty
        return public_demo.demo_owned(session, project)
    if user.role in (Role.faculty, Role.admin) or project.owner_id == user.id:
        return True
    member = session.exec(
        select(ProjectMember).where(ProjectMember.project_id == project.id, ProjectMember.user_id == user.id)
    ).first()
    return member is not None


def get_project_for_user(project_id: int, session: Session, user: User) -> Project:
    """Load a project the user may see, or raise 404 (never reveal other teams projects)."""
    project = session.get(Project, project_id)
    if project is None or not can_access_project(session, user, project):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return project
