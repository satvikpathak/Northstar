"""A rate limiter shared by every API instance, backed by one database table.

Two copies of the API run side by side during a zero-downtime deploy, and an in-memory counter would also
reset on every restart or wake-up, so the counter lives in Postgres. One atomic statement per attempt:

    INSERT ... ON CONFLICT (key) DO UPDATE
        SET count = CASE WHEN window_start = <this window> THEN count + 1 ELSE 1 END,
            window_start = <this window>
    RETURNING count

Two instances counting at the same moment both go through the row lock, so neither count is lost. Windows are
fixed (aligned to multiples of ``window`` seconds), which is simple and good enough for brute-force and abuse
limits.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import random
import time

from fastapi import HTTPException, Request, status
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session

from app.config import get_settings
from app.edge import client_ip_from_scope
from app.models import RateLimitBucket

HOUR = 3600
DAY = 86400
_table = RateLimitBucket.__table__


def _key(bucket: str, ident: str) -> str:
    secret = get_settings().jwt_secret.encode()
    return hmac.new(secret, f"{bucket}\x00{ident}".encode(), hashlib.sha256).hexdigest()


def hit(
    session: Session, bucket: str, ident: str, *, limit: int, window: int, now: float | None = None
) -> int | None:
    """Count one attempt. Returns None when it is allowed, else the seconds until the window ends."""
    if limit <= 0:
        return None
    moment = int(time.time() if now is None else now)
    start = moment - moment % window
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = (
        insert(_table)
        .values(key=_key(bucket, ident), window_start=start, count=1)
        .on_conflict_do_update(
            index_elements=[_table.c.key],
            set_={
                "count": case((_table.c.window_start == start, _table.c.count + 1), else_=1),
                "window_start": start,
            },
        )
        .returning(_table.c.count)
    )
    count = session.execute(stmt).scalar_one()
    if random.random() < 0.01:  # occasional cleanup of windows that ended over a day ago
        session.execute(delete(_table).where(_table.c.window_start < moment - 2 * DAY))
    session.commit()
    if count <= limit:
        return None
    return max(1, start + window - moment)


def too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Too many attempts. Please wait and try again.",
        headers={"Retry-After": str(retry_after)},
    )


def enforce(session: Session, checks: list[tuple[str, str, int, int]]) -> None:
    """Count each (bucket, identifier, limit, window) in order; raise 429 on the first that is over its
    limit."""
    for bucket, ident, limit, window in checks:
        retry = hit(session, bucket, ident, limit=limit, window=window)
        if retry is not None:
            raise too_many(retry)


def ip_bucket(ip: str) -> str:
    """The unit a per-IP limit counts: an IPv4 address, or an IPv6 /64 (one home or server gets a whole /64,
    so per-address counting would hand it 2^64 budgets). IPv4-mapped IPv6 counts as the IPv4 address."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def client_ip(request: Request) -> str:
    """The client as the per-IP limits count it (see ip_bucket)."""
    return ip_bucket(client_ip_from_scope(request.scope))


# Agent-run endpoints (they spend the Claude API key). Counted per IP across all accounts, so throwaway
# accounts cannot multiply the per-user hourly cap. Matched on the route template, POST only.
AGENT_RUN_ROUTES = frozenset(
    {
        "/api/projects/{project_id}/chat",
        "/api/projects/{project_id}/agents/{agent}/run",
        "/api/projects/{project_id}/submissions/{submission_id}/review",
        "/api/projects/{project_id}/checkin",
    }
)


def limit_agent_runs_by_ip(request: Request) -> None:
    """Router-level dependency for the agents router (see app/main.py)."""
    if request.method != "POST" or getattr(request.scope.get("route"), "path", "") not in AGENT_RUN_ROUTES:
        return
    from app.db import engine
    from app.services.limit_boost import effective_limit

    with Session(engine) as session:
        if _public_demo_session(request, session):
            # Replays cost no model call, but each holds a stream: a looser limit of their own.
            from app.services.public_demo import REPLAY_LIMIT_MESSAGE, write_allowed

            if not write_allowed(request.method, request.url.path):
                return  # refused with a 403 by the read-only check: not a replay, not counted

            limit = get_settings().demo_replay_rate_limit_ip
            retry = hit(session, "demo-replay-ip", client_ip(request), limit=limit, window=HOUR)
            if retry is not None:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    REPLAY_LIMIT_MESSAGE,
                    headers={"Retry-After": str(retry)},
                )
            return
        enforce(
            session, [("agent-run-ip", client_ip(request), effective_limit("agent_run_rate_limit_ip"), HOUR)]
        )


def _public_demo_session(request: Request, session: Session) -> bool:
    """Whether the request carries a valid token of a public demo account (app.services.public_demo)."""
    import jwt

    from app.auth import ALGORITHM
    from app.config import get_settings
    from app.models import User
    from app.services import public_demo

    header = request.headers.get("authorization", "")
    if not public_demo.enabled() or not header.lower().startswith("bearer "):
        return False
    try:
        payload = jwt.decode(header[7:].strip(), get_settings().jwt_secret, algorithms=[ALGORITHM])
        user = session.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        return False
    return public_demo.is_demo_user(user)
