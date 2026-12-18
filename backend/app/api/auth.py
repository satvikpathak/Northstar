"""Registration, login and the current user.

Called by: the frontend login and register forms (lib/auth.tsx) through app.main.
Calls: app.auth (hashing, tokens), app.services.rate_limit, app.models.
"""

import hmac
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Request, status
from sqlmodel import select

from app.api.deps import CurrentUser, SessionDep
from app.auth import create_token, hash_password, verify_password
from app.config import get_settings
from app.models import Role, User
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut
from app.services import public_demo
from app.services.rate_limit import DAY, HOUR, client_ip, enforce

router = APIRouter(prefix="/api/auth", tags=["auth"])
DEMO_INVITE_CODE = "faculty-demo"


@lru_cache
def _dummy_hash() -> str:
    # Checked against when the email is unknown, so login takes the same time either way.
    return hash_password("not-a-real-password")


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, session: SessionDep) -> TokenOut:
    settings = get_settings()
    ip = client_ip(request)
    # Caps account creation per address (shared across instances), so nobody scripts thousands of accounts
    # to multiply the per-user agent-run limits.
    enforce(
        session,
        [
            ("register-ip-hour", ip, settings.register_rate_limit_ip, HOUR),
            ("register-ip-day", ip, settings.register_rate_limit_ip_day, DAY),
        ],
    )
    if body.role == Role.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin accounts cannot be self-registered")
    if body.role == Role.faculty:
        settings = get_settings()
        expected = settings.faculty_invite_code
        if settings.is_production and expected == DEMO_INVITE_CODE:
            # The demo code is public (see .env.example): it must not open faculty access in production.
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Faculty registration is not configured")
        given = body.invite_code or ""
        if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "A valid faculty invite code is required")
    taken = session.exec(select(User).where(User.email == body.email)).first() is not None
    if taken or body.email in public_demo.DEMO_EMAILS:  # the demo's addresses are reserved
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(email=body.email, name=body.name, role=body.role, password_hash=hash_password(body.password))
    session.add(user)
    session.commit()
    session.refresh(user)
    return TokenOut(token=create_token(user), user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, session: SessionDep) -> TokenOut:
    settings = get_settings()
    # Every attempt counts, before the password is checked: per address (spraying many accounts), per account
    # and address (guessing one password), and per account over all addresses with a looser cap (guessing
    # from many addresses). A strict per-account limit alone would let anyone lock the owner out on purpose.
    # The counters live in the database (all instances).
    ip = client_ip(request)
    window = settings.auth_rate_window_s
    enforce(
        session,
        [
            ("login-ip", ip, settings.auth_rate_limit_ip, window),
            ("login-email-ip", f"{body.email} {ip}", settings.auth_rate_limit_email, window),
            ("login-email", body.email, settings.auth_rate_limit_email_global, window),
        ],
    )
    user = session.exec(select(User).where(User.email == body.email)).first()
    if user is None:
        verify_password(body.password, _dummy_hash())
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return TokenOut(token=create_token(user), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user
