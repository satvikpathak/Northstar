"""Background scheduler for the autonomous weekly check-in (APScheduler, in-process).

Started from the app lifespan only when SCHEDULER_ENABLED is true. Run the API with a single worker process
when the scheduler is on (or enable it on exactly one instance); as a second line of defence a project that
was checked in during the last RECENT_CHECKIN_HOURS is skipped, so two schedulers firing together do not
produce duplicate nudges in normal operation.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlmodel import Session, col, select

from app.config import Settings
from app.db import engine
from app.models import Project, ProjectStatus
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
            select(Project).where(Project.status != ProjectStatus.completed).order_by(col(Project.id))
        ).all()
        for project in projects:
            last = project.last_checkin_at
            if last is not None:
                last = last if last.tzinfo else last.replace(tzinfo=UTC)
                if moment - last < timedelta(hours=RECENT_CHECKIN_HOURS):
                    continue
            try:
                await run_checkin(session, project)
                created += 1
            except Exception:
                log.exception("Check-in failed for project %s", project.id)
                session.rollback()
    log.info("Scheduled check-in created %d nudges", created)
    return created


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
