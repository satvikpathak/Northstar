"""Project progress from milestones: percent done (weighted by effort) and the next milestone due.

The functions take any objects with the milestone attributes they read, so they work on full `Milestone`
rows and on the lightweight column tuples used by the list endpoints (one query for many projects).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from sqlmodel import Session, col, select

from app.models import Milestone


class MilestoneLike(Protocol):
    id: Any
    key: str
    title: str
    start_date: date
    due_date: date
    status: str
    effort_hours: int


@dataclass(frozen=True)
class ProjectProgress:
    progress_pct: int
    next_milestone: dict[str, Any] | None


def progress_pct(milestones: Sequence[MilestoneLike]) -> int:
    """Share of planned effort that is done, 0-100.

    Each milestone counts by its effort_hours; when no milestone has an effort estimate, each counts
    equally. A project with no milestones is at 0%.
    """
    if not milestones:
        return 0
    total = sum(max(m.effort_hours or 0, 0) for m in milestones)
    if total == 0:
        done = sum(1 for m in milestones if m.status == "done")
        return round(100 * done / len(milestones))
    done_effort = sum(max(m.effort_hours or 0, 0) for m in milestones if m.status == "done")
    return round(100 * done_effort / total)


def next_milestone(milestones: Iterable[MilestoneLike]) -> MilestoneLike | None:
    """The open milestone due soonest (ties broken by start date, then key)."""
    open_ones = [m for m in milestones if m.status != "done"]
    if not open_ones:
        return None
    return min(open_ones, key=lambda m: (m.due_date, m.start_date, m.key))


def _brief(m: MilestoneLike | None) -> dict[str, Any] | None:
    if m is None:
        return None
    return {"id": m.id, "key": m.key, "title": m.title, "due_date": m.due_date, "status": m.status}


def project_progress(milestones: Sequence[MilestoneLike]) -> ProjectProgress:
    return ProjectProgress(progress_pct(milestones), _brief(next_milestone(milestones)))


def progress_for_projects(session: Session, project_ids: Iterable[int]) -> dict[int, ProjectProgress]:
    """Progress for many projects with a single query (no per-project round trips)."""
    ids = list(project_ids)
    grouped: dict[int, list[Any]] = defaultdict(list)
    if ids:
        rows = session.exec(
            select(
                Milestone.project_id,
                Milestone.id,
                Milestone.key,
                Milestone.title,
                Milestone.start_date,
                Milestone.due_date,
                Milestone.status,
                Milestone.effort_hours,
            ).where(col(Milestone.project_id).in_(ids))
        )
        for row in rows:
            grouped[row.project_id].append(row)
    return {pid: project_progress(grouped.get(pid, [])) for pid in ids}
