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

from app.agents import llm
from app.agents.providers import PROVIDERS, ProviderAPIError, public_catalog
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
    UserApiKey,
)
from app.schemas import StrictModel
from app.services import spend_ledger, user_keys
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
        # Your saved model API key: provider, model and last four characters only, never the key.
        "ai_key": user_keys.public_view(user_keys.get_row(session, user.id)),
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
    session.exec(delete(UserApiKey).where(col(UserApiKey.user_id) == uid))  # your encrypted API key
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


# ---------------------------------------------------------------- your own model API key (BYOK)

MAX_KEY_CHARS = 400
KEY_SAVES_PER_WINDOW = 10  # per account, on top of the per-IP limit: each save calls the provider once


AI_KEY_FIELDS = {"provider", "api_key", "model"}


async def _read_key_body(request: Request) -> tuple[str, str, str | None]:
    """The PUT body, checked by hand: FastAPI's validation errors echo the request body, so the key would come
    back in a 422. Every error here names the problem, never a value."""
    try:
        raw = await request.json()
    except ValueError:
        raw = None
    if (
        not isinstance(raw, dict)
        or set(raw) - AI_KEY_FIELDS
        or not isinstance(raw.get("provider"), str)
        or not isinstance(raw.get("api_key"), str)
        or not isinstance(raw.get("model"), str | None)
    ):
        raise HTTPException(
            422, "Send a JSON object with provider and api_key (and optionally model) as text."
        )
    return raw["provider"], raw["api_key"], raw.get("model")


class AiModelIn(StrictModel):
    model: str


def _key_status(session: Session, user: User) -> dict[str, Any]:
    return {
        "storage_configured": user_keys.storage_configured(),
        "key": user_keys.public_view(user_keys.get_row(session, user.id)),
    }


def _model_for(provider_id: str, model: str | None) -> str:
    provider = PROVIDERS[provider_id]
    chosen = model or provider.default_model
    if provider.model(chosen) is None:
        allowed = ", ".join(m.id for m in provider.models)
        raise HTTPException(422, f"model must be one of {allowed}")
    return chosen


@router.get("/ai-providers")
def ai_providers(user: CurrentUser) -> list[dict[str, Any]]:
    """The providers and models you may pick, with list prices and the steps to get a key."""
    return public_catalog()


@router.get("/ai-key")
def get_ai_key(user: CurrentUser, session: SessionDep) -> dict[str, Any]:
    """Whether you saved a key: provider, model and its last four characters. The key itself is never sent."""
    return _key_status(session, user)


@router.put("/ai-key")
async def save_ai_key(request: Request, user: CurrentUser, session: SessionDep) -> dict[str, Any]:
    """Check the key with a one-token call, then store it encrypted. Replaces any saved key."""
    provider, api_key, requested_model = await _read_key_body(request)
    if provider not in PROVIDERS:
        raise HTTPException(422, f"provider must be one of {', '.join(PROVIDERS)}")
    model = _model_for(provider, requested_model)
    api_key = api_key.strip()
    # Printable ASCII only: nothing else is a key, and an HTTP library error about it could quote it.
    if (
        not 8 <= len(api_key) <= MAX_KEY_CHARS
        or not (api_key.isascii() and api_key.isprintable())
        or " " in api_key
    ):
        raise HTTPException(422, "That does not look like an API key.")
    if not user_keys.storage_configured():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Saving API keys is not configured on this server."
        )
    settings = get_settings()
    enforce(
        session,
        [
            ("ai-key-ip", client_ip(request), settings.auth_rate_limit_ip, settings.auth_rate_window_s),
            ("ai-key-user", str(user.id), KEY_SAVES_PER_WINDOW, settings.auth_rate_window_s),
        ],
    )
    try:
        await llm.validate_key(provider, api_key, model)
    except ProviderAPIError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"The key did not work: {exc.message}") from None
    user_keys.save(session, user.id, provider, model, api_key)
    return _key_status(session, user)


@router.patch("/ai-key")
async def set_ai_model(
    body: AiModelIn, request: Request, user: CurrentUser, session: SessionDep
) -> dict[str, Any]:
    """Pick another model of the same provider without entering the key again. The saved key is checked
    against the new model first (a one-token call), so a model the key cannot use is never saved. Model
    switches have their own rate-limit buckets: they can never use up the limit for saving a key."""
    row = user_keys.get_row(session, user.id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No API key is saved")
    model = _model_for(row.provider, body.model)
    stored = user_keys.load(session, user.id)
    if stored is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Your saved key can no longer be read by the server: save it again."
        )
    settings = get_settings()
    enforce(
        session,
        [
            ("ai-model-ip", client_ip(request), settings.auth_rate_limit_ip, settings.auth_rate_window_s),
            ("ai-model-user", str(user.id), KEY_SAVES_PER_WINDOW, settings.auth_rate_window_s),
        ],
    )
    try:
        await llm.validate_key(stored.provider, stored.api_key, model)
    except ProviderAPIError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Your key cannot use that model: {exc.message}"
        ) from None
    user_keys.set_model(session, row, model)
    return _key_status(session, user)


@router.delete("/ai-key", status_code=status.HTTP_204_NO_CONTENT)
def delete_ai_key(user: CurrentUser, session: SessionDep) -> Response:
    """Delete your saved key. Agent actions go back to replaying recorded runs."""
    user_keys.delete(session, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
