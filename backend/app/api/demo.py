"""POST /api/demo/session: one click into the public read-only demo, no sign-up and no password.

Only while PUBLIC_DEMO is on (404 otherwise). Issues the same kind of session token as sign-in, for the demo
student or the demo faculty account (see app.services.public_demo). Limited per client IP.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import SessionDep
from app.auth import create_token
from app.config import get_settings
from app.schemas import StrictModel, TokenOut, UserOut
from app.services import public_demo
from app.services.rate_limit import HOUR, client_ip, enforce

router = APIRouter(prefix="/api/demo", tags=["demo"])


class DemoSessionIn(StrictModel):
    role: Literal["student", "faculty"] = "student"


@router.post("/session", response_model=TokenOut)
def demo_session(request: Request, session: SessionDep, body: DemoSessionIn | None = None) -> TokenOut:
    if not public_demo.enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The public demo is not enabled")
    settings = get_settings()
    enforce(session, [("demo-session-ip", client_ip(request), settings.demo_session_rate_limit_ip, HOUR)])
    user = public_demo.account(session, (body or DemoSessionIn()).role)
    if user is None:  # loaded at startup; missing only if someone deleted it since
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The demo is being set up. Try again shortly."
        )
    return TokenOut(token=create_token(user), user=UserOut.model_validate(user))
