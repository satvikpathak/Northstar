"""Background refresh of a project's stored ML state: embeddings and the datasets' and papers' fit scores.

Read endpoints never write; they compute what they need in memory and, when the stored state is stale,
schedule ``refresh_project_ml`` as a background task. Endpoints that change what a project is about (idea,
scope, accepted scope, its datasets and papers) schedule it too, so the next read is a cache hit and other
projects' similar-project counts see the new text.
"""

from __future__ import annotations

import logging

from sqlmodel import Session, select

from app.ml.service import paper_text, project_text, rescore_project, scores_stale
from app.ml.store import ensure_items
from app.models import Paper, Project

log = logging.getLogger(__name__)


def refresh_project_in_session(session: Session, project: Project) -> None:
    """Store up-to-date embeddings of the project and its papers, and rescore its candidates when any input
    of their scores changed (fingerprint mismatch). Commits."""
    pid = project.id
    assert pid is not None
    if scores_stale(session, project):
        rescore_project(session, project)  # embeds the project and every candidate too
    papers = list(session.exec(select(Paper).where(Paper.project_id == pid)))
    ensure_items(session, "project", [(pid, project_text(session, project))], pid)
    ensure_items(session, "paper", [(p.id, paper_text(p)) for p in papers], pid)
    session.commit()


def refresh_project_ml(project_id: int) -> None:
    """Background task: refresh one project in its own session. Never raises (it only delays a cache hit)."""
    from app.db import engine  # local import: keeps the module importable without a database

    try:
        with Session(engine, expire_on_commit=False) as session:
            project = session.get(Project, project_id)
            if project is not None:
                refresh_project_in_session(session, project)
    except Exception:  # noqa: BLE001
        log.exception("Refreshing the ML state of project %s failed", project_id)
