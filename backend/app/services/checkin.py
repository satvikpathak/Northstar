"""Autonomous check-in: deterministic progress facts and health rules, then a short nudge for the team.

Health rules (first match wins; every matching reason is recorded). The numbers are the defaults of the
checkin_* settings in app/config.py:

behind
  - the deadline has passed and the project is not completed
  - two or more milestones are overdue, or a critical-path milestone is more than 7 days overdue
  - the plan is 30+ percentage points behind the timeline (time elapsed vs effort done)
  - the latest review scored below 40
at_risk
  - any milestone is overdue
  - a milestone due within 7 days has not been started
  - the plan is 15+ points behind the timeline
  - no commits in the commit window (when a GitHub repo is linked and the project is a week old)
  - the latest review scored below 60
  - no plan yet although 25% of the time has gone
  - two weeks or less to the deadline with less than 75% of the planned effort done
on_track
  - none of the above

The nudge text comes from the mentor model when an API key is configured, otherwise from a template.

Called by: app.services.scheduler (weekly cron, and POST /api/cron/checkin via app.api.ops),
    app.api.agents_routes (manual check-in).
Calls: app.agents.llm (the nudge message), app.agents.tools.github (commit count), app.services.spend_ledger,
    app.config (checkin_* rules).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlmodel import Session, col, select

from app.agents import llm
from app.agents.pricing import TokenUsage, call_usage
from app.agents.tools.github import commits_since
from app.agents.tools.project import today as project_today
from app.agents.tools.registry import ToolError
from app.config import get_settings
from app.models import AgentConfig, AgentRun, Health, Milestone, Nudge, Project, ProjectStatus, Review, utcnow
from app.services import spend_ledger
from app.services.usage_limits import budget_exceeded

log = logging.getLogger(__name__)

CommitCounter = Callable[[str, datetime], Awaitable[int]]

# ---- PROMPT ---------------------------------------------------------------------------------------------
# The check-in message prompt. It lives here (not in agents.yaml) so a one-line edit reloads by itself under
# uvicorn --reload. The facts it is given come from gather_facts and assess_health below.
NUDGE_SYSTEM_PROMPT = (
    "You write the weekly check-in message that Northstar shows on a student team's dashboard. "
    "Write 2-4 sentences in plain, warm, direct English: name the health status, the single most important "
    "fact behind it (a specific milestone, date, commit count or review score from the facts), and one "
    "concrete action for the coming week. Use only the facts given; never invent progress. No greeting, no "
    "sign-off, no markdown."
)


@dataclass
class CheckinFacts:
    today: str
    since: str
    days_to_deadline: int
    timeline_elapsed_pct: int
    milestones_total: int
    milestones_done: int
    effort_done_pct: int
    overdue: list[dict[str, Any]] = field(default_factory=list)
    due_soon_not_started: list[dict[str, Any]] = field(default_factory=list)
    next_milestone: dict[str, Any] | None = None
    github_url: str | None = None
    commits_in_window: int | None = None  # commits since `since`
    commits_error: str | None = None
    last_review_score: float | None = None
    last_review_verdict: str | None = None
    project_completed: bool = False
    project_age_days: int = 0


@dataclass
class HealthAssessment:
    health: Health
    reasons: list[str]


COMMIT_WINDOW_DAYS = 7


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def commit_window_start(project: Project, today: date) -> datetime:
    """Count commits since the last check-in, but always over at least the past week (and never before
    the project started), so an extra manual check-in cannot shrink the window to minutes and report
    "no commits"."""
    week_ago = datetime.combine(today - timedelta(days=COMMIT_WINDOW_DAYS), time.min, tzinfo=UTC)
    start = datetime.combine(project.start_date, time.min, tzinfo=UTC)
    last = _aware(project.last_checkin_at) if project.last_checkin_at else start
    return max(start, min(last, week_ago))


async def gather_facts(
    session: Session,
    project: Project,
    *,
    on: date | None = None,
    commit_counter: CommitCounter | None = None,
) -> CheckinFacts:
    today = on or project_today()
    since = commit_window_start(project, today)
    milestones = session.exec(
        select(Milestone).where(Milestone.project_id == project.id).order_by(col(Milestone.due_date))
    ).all()
    total_days = max((project.deadline - project.start_date).days, 1)
    elapsed = min(max((today - project.start_date).days, 0), total_days)
    total_effort = sum(m.effort_hours for m in milestones)
    done_effort = sum(m.effort_hours for m in milestones if m.status == "done")

    def brief(m: Milestone) -> dict[str, Any]:
        return {
            "key": m.key,
            "title": m.title,
            "due_date": m.due_date.isoformat(),
            "status": m.status,
            "on_critical_path": m.on_critical_path,
            "days_overdue": max((today - m.due_date).days, 0),
        }

    open_ms = [m for m in milestones if m.status != "done"]
    overdue = [brief(m) for m in open_ms if m.due_date < today]
    due_soon = [
        brief(m)
        for m in open_ms
        if today <= m.due_date <= today + timedelta(days=get_settings().checkin_due_soon_days)
        and m.status == "todo"
    ]
    upcoming = [m for m in open_ms if m.due_date >= today]

    review = session.exec(
        select(Review)
        .where(Review.project_id == project.id, Review.status == "done")
        .order_by(col(Review.created_at).desc(), col(Review.id).desc())
    ).first()

    commits: int | None = None
    commits_error: str | None = None
    if project.github_url:
        counter = commit_counter or commits_since
        try:
            commits = await counter(project.github_url, since)
        except ToolError as exc:
            commits_error = str(exc)
        except Exception as exc:  # network trouble must not break the check-in
            commits_error = f"GitHub check failed ({type(exc).__name__})"

    return CheckinFacts(
        today=today.isoformat(),
        since=since.isoformat(),
        days_to_deadline=(project.deadline - today).days,
        timeline_elapsed_pct=round(100 * elapsed / total_days),
        milestones_total=len(milestones),
        milestones_done=sum(1 for m in milestones if m.status == "done"),
        effort_done_pct=round(100 * done_effort / total_effort) if total_effort else 0,
        overdue=overdue,
        due_soon_not_started=due_soon,
        next_milestone=brief(upcoming[0]) if upcoming else None,
        github_url=project.github_url,
        commits_in_window=commits,
        commits_error=commits_error,
        last_review_score=review.overall_score if review else None,
        last_review_verdict=review.verdict if review else None,
        project_completed=project.status == ProjectStatus.completed,
        project_age_days=(today - project.start_date).days,
    )


def assess_health(facts: CheckinFacts) -> HealthAssessment:
    """Apply the explicit rules in the module docstring. Pure function of the facts and the checkin_* settings
    in app/config.py (the numbers in the docstring are their defaults)."""
    s = get_settings()
    behind: list[str] = []
    at_risk: list[str] = []
    has_plan = facts.milestones_total > 0
    gap = facts.timeline_elapsed_pct - facts.effort_done_pct if has_plan else 0

    if facts.days_to_deadline < 0 and not facts.project_completed:
        behind.append(f"The deadline passed {-facts.days_to_deadline} days ago.")
    if len(facts.overdue) >= s.checkin_overdue_behind_count:
        behind.append(f"{len(facts.overdue)} milestones are overdue.")
    for m in facts.overdue:
        if m["on_critical_path"] and m["days_overdue"] > s.checkin_critical_overdue_days:
            behind.append(f"Critical-path milestone {m['key']} is {m['days_overdue']} days overdue.")
    if gap >= s.checkin_gap_behind_pct:
        behind.append(
            f"Work done ({facts.effort_done_pct}%) trails time elapsed ({facts.timeline_elapsed_pct}%)."
        )
    if facts.last_review_score is not None and facts.last_review_score < s.checkin_score_behind:
        behind.append(f"The latest review scored {facts.last_review_score:.0f}/100.")

    if facts.overdue and len(facts.overdue) < s.checkin_overdue_behind_count:
        m = facts.overdue[0]
        at_risk.append(f"Milestone {m['key']} ({m['title']}) is {m['days_overdue']} days overdue.")
    for m in facts.due_soon_not_started:
        at_risk.append(f"Milestone {m['key']} is due {m['due_date']} and has not started.")
    if s.checkin_gap_at_risk_pct <= gap < s.checkin_gap_behind_pct:
        at_risk.append(
            f"Work done ({facts.effort_done_pct}%) trails time elapsed ({facts.timeline_elapsed_pct}%)."
        )
    if facts.commits_in_window == 0 and facts.project_age_days >= s.checkin_no_commit_age_days:
        at_risk.append(f"No commits since {facts.since[:10]}.")
    if (
        facts.last_review_score is not None
        and s.checkin_score_behind <= facts.last_review_score < s.checkin_score_at_risk
    ):
        at_risk.append(f"The latest review scored {facts.last_review_score:.0f}/100.")
    if not has_plan and facts.timeline_elapsed_pct >= s.checkin_no_plan_elapsed_pct:
        at_risk.append(
            f"{facts.timeline_elapsed_pct}% of the time has gone and there is no milestone plan yet."
        )
    if (
        has_plan
        and 0 <= facts.days_to_deadline <= s.checkin_final_days
        and facts.effort_done_pct < s.checkin_final_done_pct
    ):
        at_risk.append(
            f"{facts.days_to_deadline} days left with {facts.effort_done_pct}% of the planned work done."
        )

    if behind:
        return HealthAssessment(Health.behind, behind + at_risk)
    if at_risk:
        return HealthAssessment(Health.at_risk, at_risk)
    return HealthAssessment(
        Health.on_track, ["No overdue milestones and progress keeps pace with the timeline."]
    )


TITLES = {
    Health.on_track: "Check-in: on track",
    Health.at_risk: "Check-in: at risk",
    Health.behind: "Check-in: behind schedule",
}


def template_message(facts: CheckinFacts, assessment: HealthAssessment) -> str:
    parts: list[str] = []
    if assessment.health == Health.on_track:
        parts.append("Nice work - you are on track.")
    else:
        parts.append(assessment.reasons[0])
    if facts.commits_in_window is not None:
        parts.append(f"{facts.commits_in_window} commits since {facts.since[:10]}.")
    if facts.next_milestone:
        m = facts.next_milestone
        parts.append(f"Next up: {m['key']} {m['title']}, due {m['due_date']}.")
    elif facts.milestones_total == 0:
        parts.append("Next step: ask the mentor to draft a milestone plan.")
    parts.append(f"{facts.days_to_deadline} days to the deadline.")
    return " ".join(parts)


async def llm_message(
    session: Session,
    project: Project,
    facts: CheckinFacts,
    assessment: HealthAssessment,
    client: Any,
    user_id: int | None = None,
) -> str:
    """Ask the mentor's model for the nudge text; the call is recorded as an agent run (trigger=checkin)."""
    cfg = session.get(AgentConfig, "mentor")
    model = getattr(client, "model_override", None) or (cfg.model if cfg else get_settings().default_model)
    scripted = llm.is_scripted(client)  # LLM_FAKE: no model is called, so nothing is billed
    prompt = json.dumps(
        {
            "project": project.title,
            "health": assessment.health.value,
            "reasons": assessment.reasons,
            "facts": asdict(facts),
        },
        ensure_ascii=False,
    )
    run = AgentRun(
        project_id=project.id,
        agent="mentor",
        trigger="checkin",
        model=model,
        task="Write the check-in nudge",
        user_id=user_id,
    )
    session.add(run)
    session.commit()
    usage = TokenUsage()
    cost = 0.0
    request = {
        "model": model,
        "max_tokens": get_settings().nudge_max_tokens,
        # ~100 tokens (characters / 4): below the 512-token minimum cacheable prefix, so this marker is a
        # no-op today. Kept so the prompt caches if it grows; not padded to reach the minimum.
        "system": [{"type": "text", "text": NUDGE_SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": prompt}],
        "thinking": {"type": "adaptive", "display": "summarized"},
        "output_config": {"effort": "low"},
    }
    bind = session.get_bind()
    entry_id: int | None = None
    charge: float | None = None
    try:
        entry_id, problem = spend_ledger.reserve(
            bind,
            model=model,
            amount=0.0 if scripted else await spend_ledger.reservation(client, model, request),
            project_id=project.id,
            user_id=user_id,
            run_id=run.id,
            include_global=not getattr(client, "own_key", False),
        )
        if problem is not None:
            raise ValueError(problem.message)  # the caller falls back to the template text
        opened = False
        try:
            async with llm.message_stream(client, request) as stream:
                opened = True
                message = await stream.get_final_message()
        except llm.API_ERRORS as exc:
            if not opened and llm.rejected_unprocessed(exc):
                charge = 0.0  # refused outright (a 4xx) before the stream opened: nothing is billed
            raise
        usage, cost = call_usage(model, None if scripted else message.usage)
        charge = cost
        text = " ".join(b.text for b in message.content if b.type == "text").strip()
        if message.stop_reason not in ("end_turn", "stop_sequence") or not text:
            raise ValueError(f"unusable nudge (stop_reason={message.stop_reason})")
        run.status, run.final_text = "done", text
        return text
    except Exception as exc:
        run.status, run.error = "failed", str(exc)[:500]
        raise
    finally:
        if entry_id is not None:
            spend_ledger.settle(bind, entry_id, charge)
        run.input_tokens, run.output_tokens = usage.input_tokens, usage.output_tokens
        run.cache_read_tokens, run.cache_write_tokens = (
            usage.cache_read_input_tokens,
            usage.cache_creation_input_tokens,
        )
        run.cost_usd = round(cost, 6)
        run.finished_at = utcnow()
        session.add(run)
        session.commit()


async def run_checkin(
    session: Session,
    project: Project,
    *,
    on: date | None = None,
    commit_counter: CommitCounter | None = None,
    user_id: int | None = None,
) -> Nudge:
    """Run one check-in for ``project``: facts, health, nudge text; stores a Nudge and updates the project."""
    facts = await gather_facts(session, project, on=on, commit_counter=commit_counter)
    assessment = assess_health(facts)
    body = template_message(facts, assessment)
    source = "template"
    client: Any = None
    if llm.has_live_llm(session, user_id):
        # Only a check-in a user asks for uses a model, on that user's own key. The weekly scheduled one
        # (no user) is the template: nobody's key is spent without them pressing the button.
        try:
            client = llm.client_for_user(session, user_id)
        except Exception as exc:  # the deterministic message is always a valid fallback
            log.warning("Check-in nudge for project %s has no model client: %s", project.id, exc)
    if client is not None:
        # A call on the user's own key skips the shared global cap (as chat and agent runs do).
        own_key = bool(getattr(client, "own_key", False))
        over_budget = budget_exceeded(session, project.id, include_global=not own_key)
        if over_budget is not None:
            log.info("Check-in nudge for project %s uses the template: %s", project.id, over_budget.message)
        else:
            try:
                body = await llm_message(session, project, facts, assessment, client, user_id)
                source = "llm"
            except Exception as exc:  # the deterministic message is always a valid fallback
                log.warning("Check-in nudge for project %s fell back to the template: %s", project.id, exc)
    nudge = Nudge(
        project_id=project.id,
        kind="checkin",
        health=assessment.health,
        title=TITLES[assessment.health],
        body=body,
        data={"facts": asdict(facts), "reasons": assessment.reasons, "source": source},
    )
    project.health = assessment.health
    project.last_checkin_at = utcnow()
    project.updated_at = utcnow()
    session.add(nudge)
    session.add(project)
    session.commit()
    session.refresh(nudge)
    return nudge
