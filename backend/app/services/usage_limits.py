"""Cost and abuse guard, checked before any agent run starts.

Three caps, all from settings (a value of 0 or less turns that cap off):

- ``max_daily_cost_usd_global``: the sum of ``agent_run.cost_usd`` across every project and user since
  00:00 UTC. It protects the single Anthropic API key once the site is public.
- ``max_daily_cost_usd_per_project``: the sum of ``agent_run.cost_usd`` for the project since 00:00 UTC
  (delegated child runs carry the project id, so they count).
- ``max_runs_per_hour_per_user``: runs the user started in the last hour (top-level runs only, so one chat
  that delegates to a specialist counts once).

All three are checked before a run starts, and the two spend caps again before every model call inside a run
(``AgentRuntime._loop``), so a run already going can end above a cap by at most one model call. Two requests
that arrive at the same moment can both pass. It bounds spend; it is not exact accounting.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func
from sqlmodel import Session, col, select

from app.config import get_settings
from app.models import AgentRun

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


def project_cost_today(session: Session, project_id: int, now: datetime | None = None) -> float:
    start = start_of_utc_day(now or datetime.now(UTC))
    total = session.exec(
        select(func.coalesce(func.sum(AgentRun.cost_usd), 0.0)).where(
            AgentRun.project_id == project_id, col(AgentRun.started_at) >= start
        )
    ).one()
    return float(total or 0.0)


def global_cost_today(session: Session, now: datetime | None = None) -> float:
    start = start_of_utc_day(now or datetime.now(UTC))
    total = session.exec(
        select(func.coalesce(func.sum(AgentRun.cost_usd), 0.0)).where(col(AgentRun.started_at) >= start)
    ).one()
    return float(total or 0.0)


def _until_utc_midnight(now: datetime) -> int:
    reset = start_of_utc_day(now) + timedelta(days=1)
    return max(1, int((reset - now).total_seconds()))


def global_budget_exceeded(session: Session, now: datetime | None = None) -> LimitExceeded | None:
    cap = get_settings().max_daily_cost_usd_global
    if cap <= 0:
        return None
    now = _aware(now or datetime.now(UTC))
    spent = global_cost_today(session, now)
    if spent < cap:
        return None
    # The amounts are platform-wide, so they go to the log, not into a message any student can read.
    log.warning("Global daily AI budget used up: $%.2f of $%.2f", spent, cap)
    return LimitExceeded(
        message=(
            "ProjectPilot has used its total daily AI budget for all projects. "
            "Agent runs start again after 00:00 UTC."
        ),
        retry_after=_until_utc_midnight(now),
    )


def budget_exceeded(session: Session, project_id: int, now: datetime | None = None) -> LimitExceeded | None:
    """The first daily spend cap (all projects, then this project) that is used up, or None."""
    return global_budget_exceeded(session, now) or project_budget_exceeded(session, project_id, now)


def project_budget_exceeded(
    session: Session, project_id: int, now: datetime | None = None
) -> LimitExceeded | None:
    cap = get_settings().max_daily_cost_usd_per_project
    if cap <= 0:
        return None
    now = _aware(now or datetime.now(UTC))
    spent = project_cost_today(session, project_id, now)
    if spent < cap:
        return None
    return LimitExceeded(
        message=(
            f"This project has used its daily AI budget (${spent:.2f} of ${cap:.2f} today). "
            "Agent runs start again after 00:00 UTC."
        ),
        retry_after=_until_utc_midnight(now),
    )


def user_rate_exceeded(session: Session, user_id: int, now: datetime | None = None) -> LimitExceeded | None:
    limit = get_settings().max_runs_per_hour_per_user
    if limit <= 0:
        return None
    now = _aware(now or datetime.now(UTC))
    started = session.exec(
        select(AgentRun.started_at)
        .where(
            AgentRun.user_id == user_id,
            col(AgentRun.parent_run_id).is_(None),
            col(AgentRun.started_at) >= now - WINDOW,
        )
        .order_by(col(AgentRun.started_at))
    ).all()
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
    session: Session, project_id: int, user_id: int | None, now: datetime | None = None
) -> LimitExceeded | None:
    """The first cap that blocks a new run for this project and user, or None."""
    problem = budget_exceeded(session, project_id, now)
    if problem is None and user_id is not None:
        problem = user_rate_exceeded(session, user_id, now)
    return problem
