"""Cost and abuse guard, checked before any agent run starts and before every model call.

Three caps, all from settings (a value of 0 or less turns that cap off), all read from the content-free
spend ledger (``model_call_ledger``, see ``services/spend_ledger.py``), which outlives deleted projects and
runs:

- ``max_daily_cost_usd_global``: model spend across every project and user since 00:00 UTC. It protects the
  single Anthropic API key once the site is public.
- ``max_daily_cost_usd_per_project``: the project's model spend since 00:00 UTC (delegated child runs carry
  the project id, so they count).
- ``max_runs_per_hour_per_user``: top-level runs the user started in the last hour (one chat that delegates
  to a specialist counts once).

Spend is dated per model call (when it was sent), so a run that crosses midnight pays into the new day. A run
is refused up front (429) once a spend cap is used up; inside a run, each model call first reserves its
worst-case cost under a lock (``spend_ledger.reserve``) and is refused if that would pass a cap, so
concurrent runs cannot overshoot together.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlmodel import Session, col

from app.models import ModelCallLedger
from app.services.limit_boost import effective_limit

log = logging.getLogger(__name__)

WINDOW = timedelta(hours=1)


@dataclass(frozen=True)
class LimitExceeded:
    message: str
    retry_after: int  # seconds until the cap allows a new run


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def start_of_utc_day(now: datetime) -> datetime:
    return datetime.combine(_aware(now).astimezone(UTC).date(), time.min, tzinfo=UTC)


def until_utc_midnight(now: datetime) -> int:
    reset = start_of_utc_day(now) + timedelta(days=1)
    return max(1, int((reset - _aware(now)).total_seconds()))


# What a ledger row costs: its reservation until it is settled, then its real cost.
CHARGE = case(
    (col(ModelCallLedger.status) == "settled", col(ModelCallLedger.actual_usd)),
    else_=col(ModelCallLedger.reserved_usd),
)


def spent_since(db: Any, start: datetime, project_id: int | None = None) -> float:
    """Ledger spend from ``start`` on: one project's (every call), or the shared global total (all projects,
    without calls paid by users' own keys: the global cap protects the server's money only).
    ``db`` is a Session or a Connection."""
    query = select(func.coalesce(func.sum(CHARGE), 0.0)).where(
        col(ModelCallLedger.kind) == "call", col(ModelCallLedger.created_at) >= start
    )
    if project_id is not None:
        query = query.where(col(ModelCallLedger.project_id) == project_id)
    else:
        query = query.where(col(ModelCallLedger.own_key).is_(False))
    return float(db.execute(query).scalar() or 0.0)


def project_cost_today(session: Session, project_id: int, now: datetime | None = None) -> float:
    return spent_since(session, start_of_utc_day(now or datetime.now(UTC)), project_id)


def global_cost_today(session: Session, now: datetime | None = None) -> float:
    return spent_since(session, start_of_utc_day(now or datetime.now(UTC)))


def global_budget_message() -> str:
    # The amounts are platform-wide, so they go to the log, not into a message any student can read.
    return (
        "Northstar has used its total daily AI budget for all projects. "
        "Agent runs start again after 00:00 UTC."
    )


def project_budget_message(spent: float, cap: float, next_call: float | None = None) -> str:
    detail = f"${spent:.2f} of ${cap:.2f} today"
    if next_call is not None:
        detail += f"; the next step could cost up to ${next_call:.2f}"
    return f"This project has used its daily AI budget ({detail}). Agent runs start again after 00:00 UTC."


def _fits(spent: float, cap: float, next_call: float) -> bool:
    """Room left for a run whose first model call costs at least ``next_call`` (0: any room at all)."""
    return spent < cap and spent + next_call <= cap


def global_budget_exceeded(
    session: Session, now: datetime | None = None, next_call: float = 0.0
) -> LimitExceeded | None:
    now = _aware(now or datetime.now(UTC))
    cap = effective_limit("max_daily_cost_usd_global", now)
    if cap <= 0:
        return None
    spent = global_cost_today(session, now)
    if _fits(spent, cap, next_call):
        return None
    log.warning("Global daily AI budget used up: $%.2f of $%.2f", spent, cap)
    return LimitExceeded(message=global_budget_message(), retry_after=until_utc_midnight(now))


def project_budget_exceeded(
    session: Session, project_id: int, now: datetime | None = None, next_call: float = 0.0
) -> LimitExceeded | None:
    now = _aware(now or datetime.now(UTC))
    cap = effective_limit("max_daily_cost_usd_per_project", now)
    if cap <= 0:
        return None
    spent = project_cost_today(session, project_id, now)
    if _fits(spent, cap, next_call):
        return None
    message = project_budget_message(spent, cap, next_call or None)
    return LimitExceeded(message=message, retry_after=until_utc_midnight(now))


def budget_exceeded(
    session: Session,
    project_id: int,
    now: datetime | None = None,
    next_call: float = 0.0,
    include_global: bool = True,
) -> LimitExceeded | None:
    """The first daily spend cap (all projects, then this project) without room for a run, or None.

    ``next_call`` is the least the run's first model call will reserve (its ``max_tokens`` output alone), so a
    run that could not even make its first call is refused with a 429 instead of starting and failing.
    """
    shared = global_budget_exceeded(session, now, next_call) if include_global else None
    return shared or project_budget_exceeded(session, project_id, now, next_call)


def user_rate_exceeded(session: Session, user_id: int, now: datetime | None = None) -> LimitExceeded | None:
    now = _aware(now or datetime.now(UTC))
    limit = effective_limit("max_runs_per_hour_per_user", now)
    if limit <= 0:
        return None
    started = list(
        session.execute(
            select(ModelCallLedger.created_at)
            .where(
                col(ModelCallLedger.kind) == "run_start",
                col(ModelCallLedger.user_id) == user_id,
                col(ModelCallLedger.created_at) >= now - WINDOW,
            )
            .order_by(col(ModelCallLedger.created_at))
        ).scalars()
    )
    if len(started) < limit:
        return None
    # The cap allows a run again once enough of the runs in the window have aged out of it.
    frees_at = _aware(started[len(started) - limit]) + WINDOW
    wait = max(1, int((frees_at - now).total_seconds()) + 1)
    return LimitExceeded(
        message=(
            f"You have started {len(started)} agent runs in the last hour (limit {limit}). "
            f"Try again in {max(1, round(wait / 60))} minute(s)."
        ),
        retry_after=wait,
    )


def run_limit_exceeded(
    session: Session,
    project_id: int,
    user_id: int | None,
    now: datetime | None = None,
    next_call: float = 0.0,
) -> LimitExceeded | None:
    """The first cap that blocks a new run for this project and user, or None."""
    problem = budget_exceeded(session, project_id, now, next_call)
    if problem is None and user_id is not None:
        problem = user_rate_exceeded(session, user_id, now)
    return problem
