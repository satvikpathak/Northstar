"""Background scheduler for the autonomous weekly check-in (APScheduler, in-process).

Started from the app lifespan only when SCHEDULER_ENABLED is true. Run the API with a single worker process
when the scheduler is on (or enable it on exactly one instance); as a second line of defence a project that
is claimed with a conditional UPDATE before its check-in runs, and one checked in during the last
RECENT_CHECKIN_HOURS is skipped, so two schedulers firing together do not produce duplicate nudges.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import or_, update
from sqlmodel import Session, col, select

from app.config import Settings
from app.db import engine
from app.models import Project, ProjectStatus
from app.services import public_demo
from app.services.checkin import run_checkin

log = logging.getLogger(__name__)

JOB_ID = "weekly-checkin"
RECENT_CHECKIN_HOURS = 6

_scheduler: AsyncIOScheduler | None = None


async def run_all_checkins(now: datetime | None = None) -> int:
    """Check in on every active project. Returns how many nudges were created."""
    moment = now or datetime.now(UTC)
    created = 0
    with Session(engine) as session:
        projects = session.exec(
            select(Project)
            .where(Project.status != ProjectStatus.completed, public_demo.real_projects_clause())
            .order_by(col(Project.id))
        ).all()
        cutoff = moment - timedelta(hours=RECENT_CHECKIN_HOURS)
        for project in projects:
            previous = project.last_checkin_at
            if not claim_project(session, project, moment, cutoff):
                continue  # another scheduler (or a manual check-in) got there first
            try:
                await run_checkin(session, project)
                created += 1
            except Exception:
                log.exception("Check-in failed for project %s", project.id)
                session.rollback()
                release_claim(session, project, moment, previous)
    log.info("Scheduled check-in created %d nudges", created)
    return created


def claim_project(session: Session, project: Project, moment: datetime, cutoff: datetime) -> bool:
    """Atomically stamp the project as checked in unless it was checked in after ``cutoff``.

    The conditional UPDATE is the lock: when two processes fire together only one sees rowcount 1."""
    claim = (
        update(Project)
        .where(
            col(Project.id) == project.id,
            or_(col(Project.last_checkin_at).is_(None), col(Project.last_checkin_at) < cutoff),
        )
        .values(last_checkin_at=moment)
    )
    result = session.connection().execute(claim)
    session.commit()
    if result.rowcount != 1:
        return False
    session.refresh(project)
    return True


def release_claim(session: Session, project: Project, moment: datetime, previous: datetime | None) -> None:
    """Undo our claim after a failed check-in so the next run retries (unless someone checked in since)."""
    session.connection().execute(
        update(Project)
        .where(col(Project.id) == project.id, col(Project.last_checkin_at) == moment)
        .values(last_checkin_at=previous)
    )
    session.commit()


def start_scheduler(settings: Settings) -> AsyncIOScheduler | None:
    global _scheduler
    if not settings.scheduler_enabled:
        return None
    if _scheduler is not None and _scheduler.running:
        return _scheduler
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        run_all_checkins,
        CronTrigger.from_crontab(settings.checkin_cron, timezone="UTC"),
        id=JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.start()
    _scheduler = scheduler
    log.info("Check-in scheduler started (%s UTC)", settings.checkin_cron)
    return scheduler


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None
