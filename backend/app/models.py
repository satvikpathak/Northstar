"""Database models (SQLModel). Shared contract for the API, agents and scheduler."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Column, DateTime, Text
from sqlalchemy.types import TypeDecorator
from sqlmodel import Field, SQLModel

from app.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    """A timestamp stored as naive UTC and always loaded as timezone-aware UTC.

    SQLite keeps no offset, so without this a reloaded row would serialise as a naive time that browsers read
    as local time. Values are normalised to UTC on the way in, so Postgres and SQLite store the same thing.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value


class Role(StrEnum):
    student = "student"
    faculty = "faculty"
    admin = "admin"


class ProjectStatus(StrEnum):
    ideation = "ideation"
    scoped = "scoped"
    planned = "planned"
    in_progress = "in_progress"
    completed = "completed"


class Health(StrEnum):
    on_track = "on_track"
    at_risk = "at_risk"
    behind = "behind"
    unknown = "unknown"


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    name: str
    role: Role = Role.student
    password_hash: str
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class UserApiKey(SQLModel, table=True):
    """A user's own model API key, encrypted at rest (app.services.user_keys). One per user."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    provider: str  # anthropic | openai | gemini
    model: str
    ciphertext: str = Field(default="", sa_column=Column(Text, nullable=False))
    last4: str = ""
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    updated_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Project(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id", index=True)
    title: str
    idea: str = Field(sa_column=Column(Text))
    course: str = ""
    domain: str = ""
    team_size: int = 1
    weekly_hours: int = 8  # per person; used by the scheduler
    start_date: date
    deadline: date
    github_url: str | None = None
    checklist_id: int | None = Field(default=None, foreign_key="checklist.id")
    status: ProjectStatus = ProjectStatus.ideation
    health: Health = Health.unknown
    last_checkin_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    updated_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class ProjectMember(SQLModel, table=True):
    project_id: int = Field(foreign_key="project.id", primary_key=True)
    user_id: int = Field(foreign_key="user.id", primary_key=True)


class ScopeVersion(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    version: int
    problem_statement: str = Field(sa_column=Column(Text))
    objectives: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    in_scope: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    out_of_scope: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    deliverables: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    success_metrics: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    risks: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON)
    )  # {risk, likelihood, impact, mitigation}
    feasibility_score: int = 0  # 0-100
    feasibility_notes: str = Field(default="", sa_column=Column(Text))
    accepted: bool = False
    created_by: str = "agent"  # agent | user
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class DatasetCandidate(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    source: str  # huggingface | kaggle | uci | zenodo | web | other
    name: str
    url: str
    license: str = "unknown"
    size: str = ""
    modality: str = ""
    description: str = Field(default="", sa_column=Column(Text))
    fit_score: int = 0  # 0-100
    rationale: str = Field(default="", sa_column=Column(Text))
    link_ok: bool | None = None
    verified_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    status: str = "suggested"  # suggested | shortlisted | rejected
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Paper(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    title: str
    url: str
    year: int | None = None
    venue: str = ""
    authors: str = ""
    cited_by: int | None = None
    summary: str = Field(default="", sa_column=Column(Text))
    # The abstract as the search tool returned it (OpenAlex / arXiv), kept so the ML layer embeds the
    # authors' own text rather than the agent's summary. Empty when the paper did not come from a search.
    abstract: str = Field(default="", sa_column=Column(Text, nullable=False, server_default=""))
    relevance: str = Field(default="", sa_column=Column(Text))
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Milestone(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    key: str  # short stable id inside the plan, e.g. "M3"
    title: str
    description: str = Field(default="", sa_column=Column(Text))
    deliverables: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    depends_on: list[str] = Field(default_factory=list, sa_column=Column(JSON))  # milestone keys
    effort_hours: int = 0
    start_date: date
    due_date: date
    on_critical_path: bool = False
    slack_days: int = 0
    checklist_item_ids: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    status: str = "todo"  # todo | in_progress | done
    completed_at: datetime | None = Field(default=None, sa_type=UTCDateTime)


class Checklist(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(index=True, unique=True)
    name: str
    description: str = Field(default="", sa_column=Column(Text))
    # items: [{id, title, description, stage, weight, evidence}] ; stage in proposal|midterm|final|any
    items: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    is_default: bool = False
    # True once edited through the API: the YAML seeder then leaves this checklist alone.
    customized: bool = False
    updated_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Submission(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    milestone_id: int | None = Field(default=None, foreign_key="milestone.id")
    stage: str = "any"
    kind: str  # pdf | github | text | url
    title: str = ""
    file_path: str | None = None
    url: str | None = None
    text: str = Field(default="", sa_column=Column(Text))  # pasted text or extracted PDF text
    created_by: int | None = Field(default=None, foreign_key="user.id")
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Review(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    submission_id: int = Field(foreign_key="submission.id", index=True)
    checklist_id: int = Field(foreign_key="checklist.id")
    run_id: int | None = Field(default=None, foreign_key="agentrun.id")
    # items: [{item_id, title, status: met|partial|missing|na, score 0-1, evidence, feedback}]
    items: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    overall_score: float = 0.0  # 0-100, weighted
    verdict: str = ""  # e.g. "Ready", "Needs work", "At risk"
    summary: str = Field(default="", sa_column=Column(Text))
    strengths: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    next_actions: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    schedule_status: Health = Health.unknown
    status: str = "running"  # running | done | failed
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Proposal(SQLModel, table=True):
    """A change an agent wants to make; applied only after the student accepts it."""

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    run_id: int | None = Field(default=None, foreign_key="agentrun.id")
    kind: str  # scope | plan
    title: str
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "draft"  # draft | accepted | rejected
    decided_by: int | None = Field(default=None, foreign_key="user.id")
    decided_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class AgentConfig(SQLModel, table=True):
    key: str = Field(primary_key=True)  # mentor | scope | datasets | planner | reviewer
    name: str
    description: str = ""
    system_prompt: str = Field(sa_column=Column(Text))
    model: str = Field(default_factory=lambda: get_settings().default_model)  # DEFAULT_MODEL
    effort: str = "medium"  # low | medium | high | xhigh | max
    tools: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    max_steps: int = 12
    enabled: bool = True
    updated_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class AgentRun(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int | None = Field(default=None, foreign_key="project.id", index=True)
    agent: str
    parent_run_id: int | None = Field(default=None, foreign_key="agentrun.id")
    user_id: int | None = Field(default=None, foreign_key="user.id", index=True)  # who started it
    trigger: str = "chat"  # chat | review | checkin | delegate | api
    model: str = ""
    task: str = Field(default="", sa_column=Column(Text))
    status: str = "running"  # running | done | failed | refused | step_limit
    final_text: str = Field(default="", sa_column=Column(Text))
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    error: str | None = None
    started_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)
    finished_at: datetime | None = Field(default=None, sa_type=UTCDateTime)


class ModelCallLedger(SQLModel, table=True):
    """Content-free accounting of model spend; the daily caps read this, not ``agent_run``.

    One ``call`` row per model call (reserved at its worst-case cost before it is sent, then settled to its
    real cost) and one ``run_start`` row per top-level run a user starts (the hourly run limit). No prompt,
    text or other content. The ids are plain integers without foreign keys on purpose: deleting a project or
    a run must not delete or reset the spend already incurred on the API key. Deleting an account must null
    ``user_id`` (``services.spend_ledger.unlink_user``).
    """

    __tablename__ = "model_call_ledger"

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, index=True)  # call time
    kind: str = "call"  # call | run_start
    user_id: int | None = Field(default=None, index=True)
    project_id: int | None = Field(default=None, index=True)
    run_id: int | None = None
    model: str = ""
    status: str = "settled"  # reserved | settled
    reserved_usd: float = 0.0
    actual_usd: float = 0.0
    # Paid with the user's own API key: counts towards its project's cap, never towards the shared global cap.
    own_key: bool = False


class AgentStep(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="agentrun.id", index=True)
    idx: int
    type: str  # thinking | text | tool_call | tool_result | delegate | proposal | error
    tool: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    latency_ms: int | None = None
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    role: str  # user | assistant
    content: str = Field(sa_column=Column(Text))
    agent: str | None = None
    run_id: int | None = Field(default=None, foreign_key="agentrun.id")
    # True for a notice the server wrote (a run ended without an answer): shown to the team, never sent back
    # to the model as something it said.
    synthetic: bool = False
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class Nudge(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    kind: str = "checkin"  # checkin | deadline | review
    health: Health = Health.unknown
    title: str
    body: str = Field(default="", sa_column=Column(Text))
    data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    read: bool = False
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime)


class RateLimitBucket(SQLModel, table=True):
    """One fixed-window counter of the shared rate limiter (app/services/rate_limit.py).

    Kept in the database, not in memory, so a limit holds across instances and restarts. ``key`` is an
    HMAC of the bucket name and the identifier (an IP or an email), so the table never stores either in
    clear."""

    __tablename__ = "rate_limit_bucket"

    key: str = Field(primary_key=True, max_length=64)
    window_start: int  # unix seconds at which the window began
    count: int = 0
