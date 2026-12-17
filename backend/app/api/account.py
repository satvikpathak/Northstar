"""Your own data: download everything (export) and delete your account (erasure).

Identity always comes from the login token, never from the URL or the body, so one user can never export or
delete another user's data (no id is accepted anywhere here).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import delete, update
from sqlmodel import Session, SQLModel, col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.projects import delete_project_rows, project_run_ids, remove_project_uploads
from app.auth import verify_password
from app.config import get_settings
from app.ml.models import Embedding, MLScore
from app.models import (
    AgentRun,
    AgentStep,
    ChatMessage,
    DatasetCandidate,
    Milestone,
    ModelCallLedger,
    Nudge,
    Paper,
    Project,
    ProjectMember,
    Proposal,
    Review,
    Role,
    ScopeVersion,
    Submission,
    User,
)
from app.schemas import StrictModel
from app.services import spend_ledger
from app.services.rate_limit import client_ip, enforce

router = APIRouter(prefix="/api/account", tags=["account"])


class DeleteAccountIn(StrictModel):
    password: str = Field(min_length=1, max_length=128)


def _rows(
    session: Session, model: type[SQLModel], *where: Any, exclude: set[str] | None = None
) -> list[dict]:
    return [
        r.model_dump(mode="json", exclude=exclude) for r in session.exec(select(model).where(*where)).all()
    ]


def build_export(session: Session, user: User) -> dict[str, Any]:
    projects = []
    for project in session.exec(
        select(Project).where(Project.owner_id == user.id).order_by(col(Project.id))
    ).all():
        pid = project.id
        run_ids = project_run_ids(session, pid)
        projects.append(
            {
                "project": project.model_dump(mode="json"),
                "member_ids": session.exec(
                    select(ProjectMember.user_id).where(ProjectMember.project_id == pid)
                ).all(),
                "scope_versions": _rows(session, ScopeVersion, ScopeVersion.project_id == pid),
                "datasets": _rows(session, DatasetCandidate, DatasetCandidate.project_id == pid),
                "papers": _rows(session, Paper, Paper.project_id == pid),
                "milestones": _rows(session, Milestone, Milestone.project_id == pid),
                # file_path is a server path, not your data; the extracted text is included.
                "submissions": _rows(
                    session, Submission, Submission.project_id == pid, exclude={"file_path"}
                ),
                "reviews": _rows(session, Review, Review.project_id == pid),
                "proposals": _rows(session, Proposal, Proposal.project_id == pid),
                "chat_messages": _rows(session, ChatMessage, ChatMessage.project_id == pid),
                "nudges": _rows(session, Nudge, Nudge.project_id == pid),
                "agent_runs": _rows(session, AgentRun, col(AgentRun.id).in_(run_ids)) if run_ids else [],
                "agent_steps": _rows(session, AgentStep, col(AgentStep.run_id).in_(run_ids))
                if run_ids
                else [],
                # The ML layer's rows: the text each vector was made from (not the raw float bytes) and the
                # reranker's score explanations.
                "ml_embeddings": _rows(session, Embedding, Embedding.project_id == pid, exclude={"vector"}),
                "ml_scores": _rows(session, MLScore, MLScore.project_id == pid),
            }
        )
    owned_ids = [p["project"]["id"] for p in projects] or [-1]
    # Runs you started in other teams' projects are yours too (AgentRun.user_id); teammates' runs are not.
    runs_elsewhere = _rows(
        session, AgentRun, AgentRun.user_id == user.id, col(AgentRun.project_id).not_in(owned_ids)
    )
    run_ids_elsewhere = [r["id"] for r in runs_elsewhere]
    memberships = session.exec(
        select(Project.id, Project.title)
        .join(ProjectMember, col(ProjectMember.project_id) == col(Project.id))
        .where(ProjectMember.user_id == user.id, Project.owner_id != user.id)
    ).all()
    submissions_elsewhere = _rows(
        session,
        Submission,
        Submission.created_by == user.id,
        col(Submission.project_id).not_in(owned_ids),
        exclude={"file_path"},
    )
    submission_ids_elsewhere = [r["id"] for r in submissions_elsewhere]
    return {
        "format": "projectpilot-export/1",
        "user": user.model_dump(mode="json", exclude={"password_hash"}),
        "projects": projects,
        "member_of": [{"project_id": pid, "title": title} for pid, title in memberships],
        "submissions_elsewhere": submissions_elsewhere,
        # The text chunks the ML layer stored for those submissions (not the raw vectors).
        "ml_embeddings_elsewhere": _rows(
            session,
            Embedding,
            Embedding.owner_type == "submission",
            col(Embedding.owner_id).in_(submission_ids_elsewhere),
            exclude={"vector"},
        )
        if submission_ids_elsewhere
        else [],
        "agent_runs_elsewhere": runs_elsewhere,
        "agent_steps_elsewhere": _rows(session, AgentStep, col(AgentStep.run_id).in_(run_ids_elsewhere))
        if run_ids_elsewhere
        else [],
        # Content-free spend accounting of the runs and model calls you started (no prompt or text).
        "spend_ledger": _rows(session, ModelCallLedger, ModelCallLedger.user_id == user.id),
    }


@router.get("/export")
def export_my_data(user: CurrentUser, session: SessionDep) -> Response:
    return JSONResponse(
        build_export(session, user),
        headers={
            "Content-Disposition": 'attachment; filename="northstar-export.json"',
            "Cache-Control": "no-store",
        },
    )


def refuse_last_admin(session: Session) -> None:
    """409 if deleting one admin would leave none. Locks the admin rows until the transaction ends, so two
    admins deleting themselves at the same moment cannot both see the other one and both go (Postgres; the
    second waits, then sees one admin)."""
    admins = session.exec(select(User.id).where(User.role == Role.admin).with_for_update()).all()
    if len(admins) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "The last admin account cannot be deleted")


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(
    body: DeleteAccountIn, request: Request, user: CurrentUser, session: SessionDep
) -> Response:
    settings = get_settings()
    enforce(
        session,
        [("account-delete-ip", client_ip(request), settings.auth_rate_limit_ip, settings.auth_rate_window_s)],
    )
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password is incorrect")
    if user.role == Role.admin:
        refuse_last_admin(session)
    uid = user.id
    removed: list[tuple[int, list[str]]] = []
    # One transaction: projects you own (with everything in them) go; your links in other teams' projects are
    # cut.
    for project in session.exec(select(Project).where(Project.owner_id == uid)).all():
        removed.append((project.id, delete_project_rows(session, project)))
    session.exec(delete(ProjectMember).where(col(ProjectMember.user_id) == uid))
    session.exec(update(AgentRun).where(col(AgentRun.user_id) == uid).values(user_id=None))
    session.exec(update(Submission).where(col(Submission.created_by) == uid).values(created_by=None))
    session.exec(update(Proposal).where(col(Proposal.decided_by) == uid).values(decided_by=None))
    # The spend ledger keeps what the API key was charged (the daily caps need it) but loses the link to you,
    # under the ledger lock so a run still streaming cannot write your id back (spend_ledger.unlink_user).
    spend_ledger.unlink_user(session, uid)
    session.delete(user)
    session.commit()
    for project_id, files in removed:  # files only after the rows are gone for good
        remove_project_uploads(project_id, files)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
