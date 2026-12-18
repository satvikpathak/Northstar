"""The public, read-only demo (PUBLIC_DEMO=1): one click on the landing or sign-in page opens a real project
as a demo student or a demo faculty member, with no sign-up, no password and no API key.

What it is:
- Two accounts (``DEMO_ACCOUNTS``) that cannot sign in with a password: their password hash is not a bcrypt
  hash, so every password check fails. POST /api/demo/session (app.api.demo) is the only way in.
- One workspace loaded from app/demo/workspace.json: a real project with the scope, datasets, papers, plan,
  review, check-in, chat and agent runs (with every step) that the agents made on Claude. Dates are shifted
  so the project always started yesterday; a workspace older than ``REFRESH_AFTER_DAYS`` is reloaded at
  startup.
- Read-only: app.auth refuses every write by a demo account (403, ``READ_ONLY_MESSAGE``) except the agent
  actions, which replay recorded runs (app.agents.llm.has_live_llm is False for demo accounts, so no model is
  ever called), and the trained classifiers, which run locally at no AI cost.
- Scoped: a demo account sees only demo projects, also as faculty (never another user's project).

Called by: app.main (startup), app.auth (read-only and project access), app.api.demo, app.api.projects,
    app.api.faculty, app.api.insights, app.api.agents_routes, app.agents.llm.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from app.config import get_settings
from app.models import (
    AgentRun,
    AgentStep,
    ChatMessage,
    Checklist,
    DatasetCandidate,
    Milestone,
    Nudge,
    Paper,
    Project,
    Proposal,
    Review,
    Role,
    ScopeVersion,
    Submission,
    User,
)

log = logging.getLogger(__name__)

WORKSPACE = Path(__file__).resolve().parent.parent / "demo" / "workspace.json"
# role -> (email, display name). ``.invalid`` is reserved (RFC 2606): no real mailbox, no real person.
DEMO_ACCOUNTS: dict[str, tuple[str, str, Role]] = {
    "student": ("demo-student@northstar.invalid", "Ana K. (demo student)", Role.student),
    "faculty": ("demo-faculty@northstar.invalid", "Demo faculty", Role.faculty),
}
DEMO_EMAILS = frozenset(email for email, _, _ in DEMO_ACCOUNTS.values())
# Not a bcrypt hash: bcrypt.checkpw raises ValueError on it, so verify_password is False for any password.
NO_PASSWORD = "!public-demo-no-password"
READ_ONLY_PROJECT_MESSAGE = "This project belongs to the public demo and is read-only."
REPLAY_LIMIT_MESSAGE = (
    "The demo has had a lot of clicks from your network. Please wait a few minutes and try again."
)
READ_ONLY_MESSAGE = "This is a read-only demo. Sign up free to make your own."
REFRESH_AFTER_DAYS = 7  # reload the workspace (fresh dates) when it is older than this at startup

# Writes a demo account may make: agent actions (they replay recorded runs and write nothing) and the
# trained classifiers (local models, no AI cost, no writes).
ALLOWED_WRITES = [
    re.compile(p)
    for p in (
        r"^/api/projects/\d+/chat$",
        r"^/api/projects/\d+/agents/[a-z_-]+/run$",
        r"^/api/projects/\d+/submissions/\d+/review$",
        r"^/api/ml/research-area$",
        r"^/api/ml/task-types$",
    )
]
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def enabled() -> bool:
    return bool(get_settings().public_demo)


def is_demo_user(user: Any) -> bool:
    """A demo account: a demo email and the no-password marker (a real account is never one)."""
    return getattr(user, "email", None) in DEMO_EMAILS and getattr(user, "password_hash", None) == NO_PASSWORD


def is_demo_user_id(session: Session, user_id: int | None) -> bool:
    if user_id is None:
        return False
    return is_demo_user(session.get(User, user_id))


ADMIN_ONLY_MESSAGE = "The admin pages are not part of the demo."


def write_allowed(method: str, path: str) -> bool:
    """Whether a demo account may make this request (reads always; writes only from ALLOWED_WRITES)."""
    if method.upper() in SAFE_METHODS:
        return True
    return method.upper() == "POST" and any(p.match(path) for p in ALLOWED_WRITES)


def _real_demo_accounts():
    # A demo account has a demo email AND the no-password marker: a real account that somehow holds a demo
    # email is never treated as the demo's owner (its projects stay private to it).
    return col(User.email).in_(DEMO_EMAILS) & (col(User.password_hash) == NO_PASSWORD)


def demo_owner_ids():
    """A subquery of the demo accounts' ids, for ``col(Project.owner_id).in_(demo_owner_ids())``."""
    return select(User.id).where(_real_demo_accounts())


def demo_projects_clause():
    """``select(Project...).where(demo_projects_clause())``: the projects the demo accounts own."""
    return col(Project.owner_id).in_(demo_owner_ids())


def real_projects_clause():
    """``select(Project...).where(real_projects_clause())``: every project but the demo's."""
    return col(Project.owner_id).not_in(demo_owner_ids())


_PROJECT_PATH = re.compile(r"^/api/projects/(\d+)(?:/|$)")


def writes_to_demo_project(session: Session, method: str, path: str) -> bool:
    """Whether a request would change a demo-owned project (refused for real accounts: anonymous visitors
    would see the change)."""
    if not enabled() or method.upper() in SAFE_METHODS:
        return False
    match = _PROJECT_PATH.match(path)
    if match is None:
        return False
    project = session.get(Project, int(match.group(1)))
    return project is not None and demo_owned(session, project)


def demo_user_ids(session: Session) -> list[int]:
    return [i for i in session.exec(select(User.id).where(_real_demo_accounts())).all() if i]


def demo_owned(session: Session, project: Project) -> bool:
    return project.owner_id in demo_user_ids(session)


def account(session: Session, role: str) -> User | None:
    email, _, user_role = DEMO_ACCOUNTS[role]
    user = session.exec(select(User).where(User.email == email)).first()
    if user is None or user.password_hash != NO_PASSWORD or user.role != user_role:
        return None  # never hand out a session for an account the demo did not create
    return user


# ---------------------------------------------------------------- loading the workspace


@lru_cache
def workspace() -> dict[str, Any]:
    return json.loads(WORKSPACE.read_text(encoding="utf-8"))


def _shift(row: Any, days: int) -> None:
    """Move every date and datetime of ``row`` by ``days`` (the workspace keeps its own spacing)."""
    for name in type(row).model_fields:
        value = getattr(row, name)
        if isinstance(value, datetime | date):
            setattr(row, name, value + timedelta(days=days))


def _ensure_accounts(session: Session) -> dict[str, User] | None:
    """The demo accounts, created when missing. None when a demo email belongs to an account the demo did
    not create: that account is never adopted (no session for it, nothing loaded onto it)."""
    users: dict[str, User] = {}
    for role, (email, name, user_role) in DEMO_ACCOUNTS.items():
        user = session.exec(select(User).where(User.email == email)).first()
        if user is None:
            user = User(email=email, name=name, role=user_role, password_hash=NO_PASSWORD)
            session.add(user)
            session.flush()
        elif user.password_hash != NO_PASSWORD or user.role != user_role:
            log.error("Public demo off: %s belongs to an account the demo did not create", email)
            return None
        users[role] = user
    return users


def _load(session: Session, users: dict[str, User], today: date) -> Project:
    data = workspace()
    tables = data["tables"]
    source = tables["project"][0]
    days = ((today - timedelta(days=1)) - date.fromisoformat(source["start_date"])).days
    # Only a stock checklist: one staff have customized is theirs and stays out of the public demo.
    checklist = (
        session.exec(
            select(Checklist).where(
                Checklist.slug == data.get("checklist_slug"), col(Checklist.customized).is_(False)
            )
        ).first()
        if data.get("checklist_slug")
        else None
    )
    ids: dict[str, dict[int, int]] = {}

    def user_of(value: Any) -> int | None:
        return users[value].id if value in users else None

    def add(table: str, model: type, row: dict[str, Any], **fields: Any) -> Any:
        values = {k: v for k, v in row.items() if k != "id"} | fields
        obj = model.model_validate(values)
        _shift(obj, days)
        session.add(obj)
        session.flush()
        ids.setdefault(table, {})[row["id"]] = obj.id
        return obj

    project = add(
        "project",
        Project,
        source,
        owner_id=users["student"].id,
        checklist_id=checklist.id if checklist else None,
        last_checkin_at=None,
    )
    pid = project.id
    for row in tables["scopeversion"]:
        add("scopeversion", ScopeVersion, row, project_id=pid)
    for row in tables["datasetcandidate"]:
        add("datasetcandidate", DatasetCandidate, row, project_id=pid)
    for row in tables["paper"]:
        add("paper", Paper, row, project_id=pid)
    for row in tables["milestone"]:
        add("milestone", Milestone, row, project_id=pid)
    for row in tables["submission"]:
        add(
            "submission",
            Submission,
            row,
            project_id=pid,
            milestone_id=ids.get("milestone", {}).get(row.get("milestone_id")),
            created_by=user_of(row.get("created_by")),
            file_path=None,
        )
    for row in sorted(tables["agentrun"], key=lambda r: r["id"]):  # parents before children
        add(
            "agentrun",
            AgentRun,
            row,
            project_id=pid,
            parent_run_id=ids.get("agentrun", {}).get(row.get("parent_run_id")),
            user_id=user_of(row.get("user_id")),
        )
    runs = ids.get("agentrun", {})
    for row in tables["agentstep"]:
        add("agentstep", AgentStep, row, run_id=runs[row["run_id"]])
    for row in tables["review"] if checklist else []:  # a review needs its checklist (by slug, not by id)
        add(
            "review",
            Review,
            row,
            project_id=pid,
            submission_id=ids["submission"][row["submission_id"]],
            checklist_id=checklist.id,
            run_id=runs.get(row.get("run_id")),
        )
    for row in tables["proposal"]:
        add(
            "proposal",
            Proposal,
            row,
            project_id=pid,
            run_id=runs.get(row.get("run_id")),
            decided_by=user_of(row.get("decided_by")),
        )
    for row in tables["chatmessage"]:
        add("chatmessage", ChatMessage, row, project_id=pid, run_id=runs.get(row.get("run_id")))
    for row in tables["nudge"]:
        add("nudge", Nudge, row, project_id=pid)
    project.last_checkin_at = max(
        (n.created_at for n in session.exec(select(Nudge).where(Nudge.project_id == pid))), default=None
    )
    session.add(project)
    return project


def ensure_public_demo(session: Session, today: date | None = None) -> bool:
    """Create the demo accounts and load the workspace when PUBLIC_DEMO is on. Idempotent; reloads a
    workspace older than REFRESH_AFTER_DAYS. Returns True when it (re)loaded the workspace."""
    if not enabled():
        return False
    from app.api.projects import delete_project_rows  # the project delete the app itself uses

    today = today or date.today()
    users = _ensure_accounts(session)
    if users is None:
        session.rollback()
        return False
    current = session.exec(select(Project).where(Project.owner_id == users["student"].id)).all()
    fresh = [p for p in current if p.start_date >= today - timedelta(days=REFRESH_AFTER_DAYS)]
    if fresh and len(current) == 1:
        session.commit()
        return False
    from app.api.projects import remove_project_uploads

    removed = [(p.id, delete_project_rows(session, p)) for p in current]
    session.flush()
    _load(session, users, today)
    session.commit()
    for project_id, files in removed:  # only after the commit, as the app's own project delete does
        remove_project_uploads(project_id, files)
    log.info("Loaded the public demo workspace")
    return True
