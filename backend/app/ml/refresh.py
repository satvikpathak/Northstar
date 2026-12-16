"""Background refresh of a project's stored ML state: embeddings and the datasets' and papers' fit scores.

Read endpoints never write; they compute what they need in memory and, when the stored state is stale,
schedule ``refresh_project_ml`` as a background task. Endpoints that change what a project is about (idea,
scope, accepted scope, its datasets and papers) schedule it too, so the next read is a cache hit and other
projects' similar-project counts see the new text.
"""

from __future__ import annotations

import logging

from sqlmodel import Session, select

from app.ml.evidence import index_submission
from app.ml.service import paper_text, project_text, rescore_project, scores_stale
from app.ml.settings import get_ml_settings
from app.ml.store import ensure_items
from app.ml.warmup import run_when_ready, wait_for_model
from app.models import Paper, Project, Submission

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
    """Background task: refresh one project's ML state (detached while the model is still loading)."""
    run_when_ready(_refresh_project_ml, project_id)


def _refresh_project_ml(project_id: int) -> None:
    """Background task: refresh one project in its own session. Never raises (it only delays a cache hit)."""
    from app.db import engine  # local import: keeps the module importable without a database

    if not wait_for_model(get_ml_settings().background_wait_seconds):
        log.warning("Skipped the ML refresh of project %s: the embedding model is not available", project_id)
        return
    try:
        with Session(engine, expire_on_commit=False) as session:
            project = session.get(Project, project_id)
            if project is not None:
                refresh_project_in_session(session, project)
    except Exception:  # noqa: BLE001
        log.exception("Refreshing the ML state of project %s failed", project_id)


# Process-local task state (the API runs one worker process): submissions with an indexing task scheduled
# or running, and those whose task failed. Anything else without stored chunks is "not_indexed" (for example
# after a restart); the review's find_evidence indexes those when it runs.
_index_pending: set[int] = set()
_index_failures: set[int] = set()


def schedule_index(submission_id: int) -> None:
    """Mark a submission as being indexed (call when adding the background task)."""
    _index_failures.discard(submission_id)
    _index_pending.add(submission_id)


def index_submission_ml(submission_id: int) -> None:
    """Background task after an upload: index in a detached thread (embedding a long PDF takes a while)."""
    run_when_ready(_index_submission_ml, submission_id, detach=True)


def _index_submission_ml(submission_id: int) -> None:
    """Background task after an upload: chunk and embed the submission so the review finds it indexed.

    Waits for the start-up warm-up. Never raises; a failure is shown as index_status "failed" and the
    reviewer's find_evidence indexes the submission itself when it runs.
    """
    from app.db import engine  # local import: keeps the module importable without a database

    try:
        if not wait_for_model(get_ml_settings().background_wait_seconds):
            _index_failures.add(submission_id)
            log.warning("Submission %s not indexed: the embedding model is not available", submission_id)
            return
        with Session(engine, expire_on_commit=False) as session:
            submission = session.get(Submission, submission_id)
            if submission is not None and (submission.text or "").strip():
                index_submission(session, submission)
        _index_failures.discard(submission_id)
    except Exception:  # noqa: BLE001
        _index_failures.add(submission_id)
        log.exception("Indexing submission %s failed", submission_id)
    finally:
        _index_pending.discard(submission_id)


def index_statuses(session: Session, submissions: list[Submission]) -> dict[int, str]:
    """For each submission (one query): none (no text), indexed, indexing (a task is scheduled or running in
    this process), failed (its task failed) or not_indexed (no task: the review will index it)."""
    from sqlmodel import col

    from app.ml.encoder import get_encoder
    from app.ml.models import Embedding

    with_text = [s.id for s in submissions if (s.text or "").strip()]
    indexed: set[int] = set()
    if with_text:
        query = select(Embedding.owner_id).where(
            Embedding.owner_type == "submission",
            Embedding.model == get_encoder().name,
            col(Embedding.owner_id).in_(with_text),
        )
        indexed = set(session.exec(query.distinct()))
    out: dict[int, str] = {}
    for s in submissions:
        if s.id not in with_text:
            out[s.id] = "none"
        elif s.id in indexed:
            out[s.id] = "indexed"
        elif s.id in _index_pending:
            out[s.id] = "indexing"
        else:
            out[s.id] = "failed" if s.id in _index_failures else "not_indexed"
    return out
