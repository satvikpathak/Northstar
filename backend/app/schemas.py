"""Request and response models for the REST API.

Responses are built from the table models with `from_attributes`, so only the fields listed here leave the
server (a `User` never exposes `password_hash`). SQLite drops timezone info, so every timestamp is passed
through `UTCDateTime`, which marks naive values as UTC.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.models import Health, ProjectStatus, Role

# No whitespace or control characters: a NUL would give one account many rate-limit keys (Postgres drops
# it before the lookup).
EMAIL_RE = re.compile(r"^[^@\s\x00-\x1f\x7f]+@[^@\s\x00-\x1f\x7f]+\.[^@\s\x00-\x1f\x7f]+$")
# https://github.com/<owner>/<repo>, optionally with a trailing slash or ".git".
GITHUB_REPO_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


UTCDateTime = Annotated[datetime, AfterValidator(_as_utc)]


def _round_number(value: Any) -> Any:
    # Agent payloads sometimes carry 12.5 hours or a 72.0 score; round instead of rejecting the proposal.
    if isinstance(value, float) and not value.is_integer():
        return round(value)
    return value


RoundedInt = Annotated[int, BeforeValidator(_round_number)]


def normalize_email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL_RE.match(value) or len(value) > 254:
        raise ValueError("Invalid email address")
    return value


def normalize_github_repo_url(value: str) -> str:
    """Return the canonical https://github.com/<owner>/<repo> form, or raise ValueError."""
    match = GITHUB_REPO_RE.match(value.strip())
    if match is None or match["repo"] in {".", ".."}:
        raise ValueError("Must be a GitHub repository URL like https://github.com/owner/repo")
    return f"https://github.com/{match['owner']}/{match['repo']}"


# Characters that change how text around them is displayed without being visible themselves: bidi embeddings,
# overrides and isolates, directional marks, zero-width spaces/non-joiners and the byte-order mark. The
# zero-width joiner (U+200D) stays: emoji sequences need it and it changes no direction (as in
# frontend/src/lib/text.ts).
_INVISIBLE = re.compile("[\u200b\u200c\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff\x00-\x1f\x7f-\x9f]")


def clean_line(value: str) -> str:
    """A one-line name or title as people see it: no invisible, bidi or control characters; single spaces."""
    return " ".join(_INVISIBLE.sub("", value).split())


class StrictModel(BaseModel):
    """Base of every request body: unknown keys are a 422, so a client can never set a field we did not list
    (mass assignment, e.g. sending "owner_id" or "role" with a project update)."""

    model_config = ConfigDict(extra="forbid")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth


class UserOut(ORMModel):
    id: int
    email: str
    name: str
    role: Role
    # True for the public demo accounts: the app shows the read-only demo bar and disables writes.
    demo: bool = False

    @model_validator(mode="wrap")
    @classmethod
    def _mark_demo(cls, data: Any, handler: Any) -> UserOut:
        from app.services.public_demo import is_demo_user

        out = handler(data)
        if hasattr(data, "password_hash"):  # built from the User row, where the demo marker lives
            out.demo = is_demo_user(data)
        return out  # built from a UserOut or its dict: keeps the flag it carries


class RegisterIn(StrictModel):
    email: str
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: Role = Role.student
    invite_code: str | None = None  # required when role is faculty

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("password")
    @classmethod
    def _bcrypt_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:  # bcrypt only uses the first 72 bytes
            raise ValueError("Password must be at most 72 bytes")
        return value

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = clean_line(value)
        if not value:
            raise ValueError("Name must not be blank")
        return value


class LoginIn(StrictModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        # Not the full email check (a login with a malformed address just fails), but control characters are
        # refused: the rate-limit key must name the same account the database lookup finds.
        if re.search(r"[\x00-\x1f\x7f]", value):
            raise ValueError("Invalid email address")
        return value.strip().lower()


class TokenOut(BaseModel):
    token: str
    user: UserOut


# ---------------------------------------------------------------- checklists

Stage = Literal["proposal", "midterm", "final", "any"]


class ChecklistItem(StrictModel):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    stage: Stage = "any"
    weight: float = Field(default=1.0, gt=0, le=100)
    evidence: str = Field(default="", max_length=4000)


class ChecklistIn(StrictModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    items: list[ChecklistItem] = Field(min_length=1, max_length=100)
    is_default: bool = False

    @model_validator(mode="after")
    def _unique_item_ids(self) -> ChecklistIn:
        ids = [item.id for item in self.items]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"Duplicate checklist item ids: {', '.join(duplicates)}")
        return self


class ChecklistOut(ORMModel):
    id: int
    slug: str
    name: str
    description: str
    items: list[dict[str, Any]]
    is_default: bool
    customized: bool
    updated_at: UTCDateTime


class ChecklistBrief(ORMModel):
    id: int
    slug: str
    name: str


# ---------------------------------------------------------------- project children


Level = Literal["low", "medium", "high"]
_LEVEL_ALIASES = {
    "moderate": "medium",
    "med": "medium",
    "mid": "medium",
    "very high": "high",
    "very low": "low",
}


class RiskIn(StrictModel):
    risk: str = Field(min_length=1, max_length=2000)
    likelihood: Level = "medium"
    impact: Level = "medium"
    mitigation: str = Field(default="", max_length=2000)

    @field_validator("likelihood", "impact", mode="before")
    @classmethod
    def _level(cls, value: Any) -> Any:
        # Agents write "Medium" or "moderate"; accept those spellings instead of rejecting the whole scope.
        if isinstance(value, str):
            value = value.strip().lower()
            return _LEVEL_ALIASES.get(value, value)
        return value


class ScopeIn(StrictModel):
    problem_statement: str = Field(min_length=1, max_length=10_000)
    objectives: list[str] = Field(default_factory=list, max_length=50)
    in_scope: list[str] = Field(default_factory=list, max_length=50)
    out_of_scope: list[str] = Field(default_factory=list, max_length=50)
    deliverables: list[str] = Field(default_factory=list, max_length=50)
    success_metrics: list[str] = Field(default_factory=list, max_length=50)
    risks: list[RiskIn] = Field(default_factory=list, max_length=50)
    feasibility_score: RoundedInt = Field(default=0, ge=0, le=100)
    feasibility_notes: str = Field(default="", max_length=10_000)

    @field_validator("problem_statement")
    @classmethod
    def _statement(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Must not be blank")
        return value.strip()

    @field_validator("objectives", "in_scope", "out_of_scope", "deliverables", "success_metrics")
    @classmethod
    def _clean_list(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v.strip()]


class ScopeOut(ORMModel):
    id: int
    project_id: int
    version: int
    problem_statement: str
    objectives: list[str]
    in_scope: list[str]
    out_of_scope: list[str]
    deliverables: list[str]
    success_metrics: list[str]
    risks: list[dict[str, Any]]
    feasibility_score: int
    feasibility_notes: str
    accepted: bool
    created_by: str
    created_at: UTCDateTime


class MilestoneOut(ORMModel):
    id: int
    project_id: int
    key: str
    title: str
    description: str
    deliverables: list[str]
    depends_on: list[str]
    effort_hours: int
    start_date: date
    due_date: date
    on_critical_path: bool
    slack_days: int
    checklist_item_ids: list[str]
    status: str
    completed_at: UTCDateTime | None


class MilestoneUpdate(StrictModel):
    """Only the fields sent are changed. Setting status to done records completed_at."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    deliverables: list[str] | None = Field(default=None, max_length=50)
    effort_hours: int | None = Field(default=None, ge=0, le=5000)
    start_date: date | None = None
    due_date: date | None = None
    status: Literal["todo", "in_progress", "done"] | None = None


class DatasetOut(ORMModel):
    id: int
    project_id: int
    source: str
    name: str
    url: str
    license: str
    size: str
    modality: str
    description: str
    fit_score: int
    # "ml": fit_score is the hybrid reranker's score; "agent_estimate": no ML score matches it (the encoder
    # was not loaded or the rescore failed), so it is the Dataset Scout's own guess.
    score_source: Literal["ml", "agent_estimate"] = "agent_estimate"
    rationale: str
    link_ok: bool | None
    verified_at: UTCDateTime | None
    status: str
    created_at: UTCDateTime


class DatasetUpdate(StrictModel):
    status: Literal["suggested", "shortlisted", "rejected"]


class PaperOut(ORMModel):
    id: int
    project_id: int
    title: str
    url: str
    year: int | None
    venue: str
    authors: str
    cited_by: int | None
    summary: str
    relevance: str
    score_source: Literal["ml"] | None = None  # "ml" once the reranker scored it; papers have no agent score
    created_at: UTCDateTime


class SubmissionOut(BaseModel):
    """A submission without its full text (lists stay small); `text_preview` is the first 500 characters."""

    id: int
    project_id: int
    milestone_id: int | None
    stage: str
    kind: str
    title: str
    url: str | None
    has_file: bool
    text_chars: int
    text_preview: str
    created_by: int | None
    created_at: UTCDateTime
    # Embedding index for the reviewer's evidence search: none, indexing, indexed, failed or not_indexed
    index_status: str = "none"


class SubmissionDetail(SubmissionOut):
    text: str


class ReviewOut(ORMModel):
    id: int
    project_id: int
    submission_id: int
    checklist_id: int
    run_id: int | None
    items: list[dict[str, Any]]
    overall_score: float
    verdict: str
    summary: str
    strengths: list[str]
    next_actions: list[str]
    schedule_status: Health
    status: str
    created_at: UTCDateTime


class NudgeOut(ORMModel):
    id: int
    project_id: int
    kind: str
    health: Health
    title: str
    body: str
    data: dict[str, Any]
    read: bool
    created_at: UTCDateTime


class NudgeUpdate(StrictModel):
    read: bool


class ProposalOut(ORMModel):
    id: int
    project_id: int
    run_id: int | None
    kind: str
    title: str
    payload: dict[str, Any]
    status: str
    decided_by: int | None
    decided_at: UTCDateTime | None
    created_at: UTCDateTime


# ---------------------------------------------------------------- projects


class ProjectCreate(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    idea: str = Field(min_length=1, max_length=20_000)
    course: str = Field(default="", max_length=120)
    domain: str = Field(default="", max_length=120)
    team_size: int = Field(default=1, ge=1, le=20)
    weekly_hours: int = Field(default=8, ge=1, le=80)
    start_date: date
    deadline: date
    github_url: str | None = None
    checklist_id: int | None = None

    @field_validator("title", "idea")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Must not be blank")
        return value.strip()

    @field_validator("title", "course", "domain")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = clean_line(value)
        if value and not cleaned:
            raise ValueError("Must contain visible text")
        return cleaned

    @field_validator("github_url")
    @classmethod
    def _github(cls, value: str | None) -> str | None:
        return normalize_github_repo_url(value) if value else None

    @model_validator(mode="after")
    def _dates(self) -> ProjectCreate:
        if self.deadline <= self.start_date:
            raise ValueError("deadline must be after start_date")
        return self


class ProjectUpdate(StrictModel):
    """Every field optional; only the fields sent are changed."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    idea: str | None = Field(default=None, min_length=1, max_length=20_000)
    course: str | None = Field(default=None, max_length=120)
    domain: str | None = Field(default=None, max_length=120)
    team_size: int | None = Field(default=None, ge=1, le=20)
    weekly_hours: int | None = Field(default=None, ge=1, le=80)
    start_date: date | None = None
    deadline: date | None = None
    github_url: str | None = None
    checklist_id: int | None = None
    status: ProjectStatus | None = None

    @field_validator("title", "course", "domain")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_line(value)
        if value and not cleaned:
            raise ValueError("Must contain visible text")
        return cleaned

    @field_validator("github_url")
    @classmethod
    def _github(cls, value: str | None) -> str | None:
        return normalize_github_repo_url(value) if value else None


class ProjectOut(ORMModel):
    id: int
    owner_id: int
    title: str
    idea: str
    course: str
    domain: str
    team_size: int
    weekly_hours: int
    start_date: date
    deadline: date
    github_url: str | None
    checklist_id: int | None
    status: ProjectStatus
    health: Health
    last_checkin_at: UTCDateTime | None
    created_at: UTCDateTime
    updated_at: UTCDateTime


class NextMilestoneOut(BaseModel):
    id: int
    key: str
    title: str
    due_date: date
    status: str


class ProjectSummary(BaseModel):
    id: int
    owner_id: int
    title: str
    course: str
    status: ProjectStatus
    health: Health
    start_date: date
    deadline: date
    progress_pct: int
    next_milestone: NextMilestoneOut | None
    open_nudges: int


class ProjectDetail(ProjectOut):
    progress_pct: int
    next_milestone: NextMilestoneOut | None
    owner: UserOut
    members: list[UserOut]
    checklist: ChecklistBrief | None
    scope: ScopeOut | None
    milestones: list[MilestoneOut]
    datasets: list[DatasetOut]
    papers: list[PaperOut]
    latest_review: ReviewOut | None
    nudges: list[NudgeOut]
    pending_proposals: list[ProposalOut]


class MemberIn(StrictModel):
    email: str

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)


# ---------------------------------------------------------------- proposals


class PlanMilestoneIn(BaseModel):
    key: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10_000)
    deliverables: list[str] = Field(default_factory=list, max_length=50)
    depends_on: list[str] = Field(default_factory=list, max_length=50)
    effort_hours: RoundedInt = Field(default=0, ge=0, le=5000)
    start_date: date
    due_date: date
    on_critical_path: bool = False
    slack_days: RoundedInt = Field(default=0, ge=0)
    checklist_item_ids: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Milestone title must not be blank")
        return value.strip()

    @model_validator(mode="after")
    def _dates(self) -> PlanMilestoneIn:
        if self.due_date < self.start_date:
            raise ValueError(f"Milestone {self.key}: due_date is before start_date")
        return self


class PlanPayload(BaseModel):
    """Payload of a `kind="plan"` proposal (see docs/API.md).

    Lenient on purpose for the agent's own payload (extra keys from the model are dropped); a payload
    edited by the student is validated with extra="forbid" in app/services/proposals.py."""

    summary: str = Field(default="", max_length=10_000)
    fits_deadline: bool = True
    critical_path: list[str] = Field(default_factory=list)
    milestones: list[PlanMilestoneIn] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _consistent(self) -> PlanPayload:
        keys = [m.key for m in self.milestones]
        duplicates = sorted({k for k in keys if keys.count(k) > 1})
        if duplicates:
            raise ValueError(f"Duplicate milestone keys: {', '.join(duplicates)}")
        known = set(keys)
        for m in self.milestones:
            unknown = [d for d in m.depends_on if d not in known]
            if unknown:
                raise ValueError(f"Milestone {m.key} depends on unknown milestones: {', '.join(unknown)}")
            if m.key in m.depends_on:
                raise ValueError(f"Milestone {m.key} depends on itself")
        unknown_cp = [k for k in self.critical_path if k not in known]
        if unknown_cp:
            raise ValueError(f"critical_path has unknown milestones: {', '.join(unknown_cp)}")
        cycle = _find_cycle({m.key: m.depends_on for m in self.milestones})
        if cycle:
            raise ValueError(f"Milestone dependencies form a cycle: {' -> '.join(cycle)}")
        return self


def _find_cycle(graph: dict[str, list[str]]) -> list[str] | None:
    """Return one dependency cycle as a list of keys, or None (iterative DFS, three colours)."""
    state: dict[str, int] = {}  # 1 = on the current path, 2 = finished
    for root in graph:
        if state.get(root):
            continue
        path: list[str] = []
        stack: list[tuple[str, int]] = [(root, 0)]
        while stack:
            node, idx = stack.pop()
            if idx == 0:
                state[node] = 1
                path.append(node)
            deps = graph.get(node, [])
            if idx < len(deps):
                stack.append((node, idx + 1))
                nxt = deps[idx]
                if state.get(nxt) == 1:
                    return path[path.index(nxt) :] + [nxt]
                if not state.get(nxt):
                    stack.append((nxt, 0))
            else:
                state[node] = 2
                path.pop()
    return None


class ScopePayload(ScopeIn):
    """Payload of a `kind="scope"` proposal: the scope fields (see docs/API.md)."""


class ProposalAccept(StrictModel):
    """Optional body of the accept endpoint: an edited payload that replaces the agent's one."""

    payload: dict[str, Any] | None = None


class ProposalApplyResult(BaseModel):
    proposal: ProposalOut
    scope: ScopeOut | None = None
    milestones: list[MilestoneOut] | None = None


# ---------------------------------------------------------------- faculty


class LastReviewBrief(BaseModel):
    id: int
    overall_score: float
    verdict: str
    created_at: UTCDateTime


class FacultyOverviewRow(BaseModel):
    id: int
    title: str
    course: str
    owner: UserOut
    team_size: int
    member_count: int
    status: ProjectStatus
    health: Health
    start_date: date
    deadline: date
    progress_pct: int
    next_milestone: NextMilestoneOut | None
    open_nudges: int
    pending_proposals: int
    last_review: LastReviewBrief | None
    last_review_score: float | None
    runs_count: int
    runs_cost_usd: float
    last_checkin_at: UTCDateTime | None
