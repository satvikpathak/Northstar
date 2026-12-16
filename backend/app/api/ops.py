"""Operations endpoints called by a scheduler, not by people.

POST /api/cron/checkin runs the weekly autonomous check-in. A free Render instance can sleep, restart or run
twice during a deploy, so the in-process APScheduler is unreliable there: production sets
SCHEDULER_ENABLED=false and the edge Worker's weekly Cron Trigger calls this endpoint instead. It is 404
unless CRON_SECRET is set, POST only, needs ``Authorization: Bearer <CRON_SECRET>`` (constant-time compare)
and still sits behind the edge gate.
"""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, status

from app.config import get_settings
from app.edge import secret_matches
from app.services.scheduler import run_all_checkins

router = APIRouter(prefix="/api/cron", tags=["ops"])


@router.post("/checkin")
async def cron_checkin(authorization: str | None = Header(default=None)) -> dict[str, int]:
    secret = get_settings().cron_secret
    if not secret:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme != "Bearer" or not secret_matches(token, secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unauthorized")
    return {"nudges": await run_all_checkins()}
