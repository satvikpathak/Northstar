"""Lane B routes: chat and agent runs (SSE), reviews, check-ins, run traces, agent admin and usage stats.

Called by: the frontend (lib/api.ts, used by lib/queries.ts and lib/use-agent-stream.ts) through app.main.
Calls: app.agents.runtime (AgentRuntime), app.agents.seed, app.services.usage_limits, app.services.checkin,
    app.config.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import Field
from sqlmodel import Session, col, or_, select
from sse_starlette.sse import EventSourceResponse

from app.agents import llm
from app.agents.pricing import ALLOWED_MODELS
from app.agents.runtime import LIVE_REVIEWS, AgentRuntime
from app.agents.seed import EFFORTS, load_seed_agents, reset_agent
from app.agents.tools.project import resolve_checklist
from app.agents.tools.registry import all_tools, list_tools
from app.auth import can_access_project, get_current_user, get_project_for_user, require_role
from app.config import get_settings
from app.db import engine, get_session
from app.demo import recorded, replay_slots
from app.models import (
    AgentConfig,
    AgentRun,
    AgentStep,
    ChatMessage,
    Project,
    Review,
    Role,
    Submission,
    User,
    utcnow,
)
from app.schemas import StrictModel
from app.services import public_demo, spend_ledger, user_keys
from app.services.checkin import run_checkin
from app.services.usage_limits import budget_exceeded

router = APIRouter(prefix="/api", tags=["agents"])

CHAT_AGENTS = ("mentor", "scope", "datasets", "planner")
RUN_AGENTS = ("scope", "datasets", "planner")
# History length, message length and the SSE ping interval are in app/config.py (agent_history_turns,
# chat_max_chars, sse_ping_seconds).


def get_runtime() -> AgentRuntime:
    """Dependency so tests (or a future worker setup) can swap the runtime."""
    return AgentRuntime()


# ---------------------------------------------------------------- request bodies


class ChatIn(StrictModel):
    message: str = Field(min_length=1, max_length=get_settings().chat_max_chars)
    agent: str = "mentor"


class RunIn(StrictModel):
    task: str = Field(min_length=1, max_length=get_settings().chat_max_chars)


class ReviewIn(StrictModel):
    checklist_id: int | None = None


class AgentConfigUpdate(StrictModel):
    system_prompt: str | None = Field(default=None, min_length=1, max_length=30000)
    model: str | None = None
    effort: str | None = None
    tools: list[str] | None = None
    max_steps: int | None = Field(default=None, ge=1, le=50)
    enabled: bool | None = None


# ---------------------------------------------------------------- helpers


def _sse(events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, str]]:
    async def gen() -> AsyncIterator[dict[str, str]]:
        try:
            async for event in events:
                yield {
                    "event": event["type"],
                    "data": json.dumps(event["data"], ensure_ascii=False, default=str),
                }
        finally:
            # A dropped client closes this generator; close the inner one now too, so its own cleanup (a
            # replay slot, a run's bookkeeping) runs at once rather than whenever it is garbage-collected.
            close = getattr(events, "aclose", None)
            if close is not None:
                await close()

    return gen()


def _stream(
    events: AsyncIterator[dict[str, Any]], headers: dict[str, str] | None = None
) -> EventSourceResponse:
    return EventSourceResponse(
        _sse(events),
        ping=get_settings().sse_ping_seconds,
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", **(headers or {})},
    )


def _replay(request: Request, user: User, run_id: int) -> EventSourceResponse:
    """Stream a recorded run. Public demo sessions share a capped pool of replay streams (429 before the
    stream opens when it is full); a signed-in user without a key replays on their own project, unpooled."""
    from app.services.rate_limit import client_ip

    if not public_demo.is_demo_user(user):
        return _stream(recorded.replay(run_id))
    ip = client_ip(request)
    if not replay_slots.has_room(ip):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, replay_slots.BUSY_MESSAGE, headers={"Retry-After": "30"}
        )
    return _stream(replay_slots.guarded(ip, recorded.replay(run_id)))


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def run_dict(run: AgentRun, children: list[AgentRun] | None = None) -> dict[str, Any]:
    duration = None
    if run.finished_at and run.started_at:
        finished = run.finished_at if run.finished_at.tzinfo else run.finished_at.replace(tzinfo=UTC)
        started = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=UTC)
        duration = int((finished - started).total_seconds() * 1000)
    kids = children or []
    return {
        "id": run.id,
        "project_id": run.project_id,
        "agent": run.agent,
        "parent_run_id": run.parent_run_id,
        "trigger": run.trigger,
        "model": run.model,
        "task": run.task,
        "status": run.status,
        "final_text": run.final_text,
        "error": run.error,
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "cache_read_tokens": run.cache_read_tokens,
        "cache_write_tokens": run.cache_write_tokens,
        "cost_usd": run.cost_usd,
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "duration_ms": duration,
        "child_run_ids": [c.id for c in kids],
        "total_cost_usd": round(run.cost_usd + sum(c.cost_usd for c in kids), 6),
        "total_tokens": run.input_tokens
        + run.output_tokens
        + sum(c.input_tokens + c.output_tokens for c in kids),
    }


def step_dict(step: AgentStep) -> dict[str, Any]:
    return {
        "id": step.id,
        "idx": step.idx,
        "type": step.type,
        "tool": step.tool,
        "payload": step.payload,
        "latency_ms": step.latency_ms,
        "created_at": _iso(step.created_at),
    }


def config_dict(cfg: AgentConfig) -> dict[str, Any]:
    return {
        "key": cfg.key,
        "name": cfg.name,
        "description": cfg.description,
        "system_prompt": cfg.system_prompt,
        "model": cfg.model,
        "effort": cfg.effort,
        "tools": cfg.tools,
        "max_steps": cfg.max_steps,
        "enabled": cfg.enabled,
        "updated_at": _iso(cfg.updated_at),
    }


def _descendants(session: Session, run_ids: list[int]) -> dict[int, list[AgentRun]]:
    """Map each run id to all of its descendant runs (children, grandchildren)."""
    result: dict[int, list[AgentRun]] = {rid: [] for rid in run_ids}
    frontier = {rid: rid for rid in run_ids}  # child id -> root id
    while frontier:
        kids = session.exec(select(AgentRun).where(col(AgentRun.parent_run_id).in_(list(frontier)))).all()
        next_frontier: dict[int, int] = {}
        for kid in kids:
            root = frontier[kid.parent_run_id]  # type: ignore[index]
            result[root].append(kid)
            next_frontier[kid.id] = root  # type: ignore[index]
        frontier = next_frontier
    return result


def failed_reply(reason: str | None) -> str:
    """The assistant chat message stored when a chat run ends without an answer."""
    return f"Sorry, I could not answer this time ({reason or 'the run failed'}). Please try again."


def enforce_run_limits(
    session: Session, project_id: int, user: User, agent: str = "mentor", max_tokens: int | None = None
) -> None:
    """429 (before any stream opens) when a daily budget has no room for the run's first model call, or the
    user's hourly runs are used up."""
    cfg = session.get(AgentConfig, agent)
    tokens = get_settings().agent_max_tokens if max_tokens is None else max_tokens
    own = user_keys.load(session, user.id)  # runs on the user's own key skip the shared global cap
    model = own.model if own is not None else (cfg.model if cfg else "")
    first_call = spend_ledger.least_reservation(model, tokens)
    problem = budget_exceeded(session, project_id, next_call=first_call, include_global=own is None)
    if problem is None:  # checks the hourly limit and counts this run in one locked step
        problem = spend_ledger.claim_run_slot(session.get_bind(), user_id=user.id, project_id=project_id)
    if problem is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            problem.message,
            headers={"Retry-After": str(problem.retry_after)},
        )


def _load_run(session: Session, run_id: int, user: User) -> AgentRun:
    run = session.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    if run.project_id is None:
        if user.role not in (Role.faculty, Role.admin) or public_demo.is_demo_user(user):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    else:
        from app.models import Project

        project = session.get(Project, run.project_id)
        if project is None or not can_access_project(session, user, project):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    return run


# ---------------------------------------------------------------- chat


@router.post("/projects/{project_id}/chat")
async def chat(
    project_id: int,
    body: ChatIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
    runtime: AgentRuntime = Depends(get_runtime),
) -> EventSourceResponse:
    project = get_project_for_user(project_id, session, user)
    if body.agent not in CHAT_AGENTS:
        raise HTTPException(422, f"agent must be one of {', '.join(CHAT_AGENTS)}")
    if not llm.has_live_llm(session, user.id):  # demo mode: replay a recorded run, write nothing
        return _replay(request, user, recorded.pick_chat(body.message))
    enforce_run_limits(session, project.id, user, body.agent)
    previous = session.exec(
        select(ChatMessage)
        .where(ChatMessage.project_id == project.id)
        .order_by(col(ChatMessage.created_at).desc(), col(ChatMessage.id).desc())
        .limit(get_settings().agent_history_turns)
    ).all()
    # Server-written notices (``synthetic``) and a failed or refused run's partial answer are shown to the
    # team but not sent back to the model as something it said.
    failed_runs = set(
        session.exec(
            select(AgentRun.id).where(
                col(AgentRun.id).in_([m.run_id for m in previous if m.role == "assistant" and m.run_id]),
                col(AgentRun.status).in_(["failed", "refused"]),
            )
        ).all()
    )
    history = [
        {"role": m.role, "content": m.content}
        for m in reversed(previous)
        if not (m.role == "assistant" and (m.synthetic or m.run_id in failed_runs))
    ]
    session.add(
        ChatMessage(project_id=project.id, role="user", content=body.message.strip(), agent=body.agent)
    )
    session.commit()

    async def events() -> AsyncIterator[dict[str, Any]]:
        top_run: int | None = None
        replied = False

        def reply(content: str, synthetic: bool) -> None:
            nonlocal replied
            replied = True
            with Session(engine) as db:
                db.add(
                    ChatMessage(
                        project_id=project_id,
                        role="assistant",
                        content=content,
                        agent=body.agent,
                        run_id=top_run,
                        synthetic=synthetic,
                    )
                )
                db.commit()

        try:
            async for event in runtime.run(
                body.agent,
                project_id=project_id,
                task=body.message.strip(),
                trigger="chat",
                history=history,
                user_id=user.id,
            ):
                data = event["data"]
                if event["type"] == "run_started" and top_run is None:
                    top_run = data["run_id"]
                if event["type"] == "run_finished" and data["run_id"] == top_run and not replied:
                    # A run that ends without an answer (model error, refusal, budget) still gets a reply,
                    # so the student's message is never left without one in the chat history.
                    status_note = data.get("status") if data.get("status") != "done" else None
                    reason = data.get("error") or status_note
                    if data.get("final_text"):
                        reply(data["final_text"], synthetic=False)
                    else:
                        reply(failed_reply(reason), synthetic=True)
                yield event
        finally:
            if not replied:
                reply(failed_reply("the answer was interrupted before it finished"), synthetic=True)

    return _stream(events())


@router.get("/projects/{project_id}/chat")
def chat_history(
    project_id: int,
    limit: int = Query(default=200, ge=1, le=1000),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    project = get_project_for_user(project_id, session, user)
    rows = session.exec(
        select(ChatMessage)
        .where(ChatMessage.project_id == project.id)
        .order_by(col(ChatMessage.created_at).desc(), col(ChatMessage.id).desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "agent": m.agent,
            "run_id": m.run_id,
            "synthetic": m.synthetic,
            "created_at": _iso(m.created_at),
        }
        for m in reversed(rows)
    ]


# ---------------------------------------------------------------- specialist runs and reviews


@router.post("/projects/{project_id}/agents/{agent}/run")
async def run_agent(
    project_id: int,
    agent: str,
    body: RunIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
    runtime: AgentRuntime = Depends(get_runtime),
) -> EventSourceResponse:
    project = get_project_for_user(project_id, session, user)
    if agent == "reviewer":
        raise HTTPException(
            422,
            "Run the reviewer with POST /projects/{id}/submissions/{sid}/review",
        )
    if agent not in RUN_AGENTS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown agent '{agent}'")
    if not llm.has_live_llm(session, user.id):  # demo mode
        return _replay(request, user, recorded.AGENT_RUNS[agent])
    enforce_run_limits(session, project.id, user, agent)
    return _stream(
        runtime.run(agent, project_id=project.id, task=body.task.strip(), trigger="api", user_id=user.id)
    )


@router.post("/projects/{project_id}/submissions/{submission_id}/review")
async def review_submission(
    project_id: int,
    submission_id: int,
    request: Request,
    body: ReviewIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
    runtime: AgentRuntime = Depends(get_runtime),
) -> EventSourceResponse:
    project = get_project_for_user(project_id, session, user)
    submission = session.get(Submission, submission_id)
    if submission is None or submission.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found")
    requested = body.checklist_id if body else None
    checklist = resolve_checklist(session, project, requested)
    if checklist is None or (requested is not None and checklist.id != requested):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Checklist not found")
    if not llm.has_live_llm(session, user.id):  # demo mode: no review row is created
        return _replay(request, user, recorded.AGENT_RUNS["reviewer"])
    enforce_run_limits(session, project.id, user, "reviewer")
    review = Review(
        project_id=project.id, submission_id=submission.id, checklist_id=checklist.id, status="running"
    )
    session.add(review)
    session.commit()
    session.refresh(review)
    review_id = review.id
    extra = {"review_id": review_id, "submission_id": submission.id, "checklist_id": checklist.id}
    title = f", {submission.title!r}" if submission.title else ""
    task = (
        f"Review submission #{submission.id} ({submission.kind}, stage {submission.stage}{title}) "
        f"against the checklist {checklist.name!r}."
    )

    async def events() -> AsyncIterator[dict[str, Any]]:
        top_run: int | None = None
        LIVE_REVIEWS.add(review_id)
        try:
            async for event in runtime.run(
                "reviewer", project_id=project_id, task=task, trigger="review", extra=extra, user_id=user.id
            ):
                if event["type"] == "run_started" and top_run is None:
                    top_run = event["data"]["run_id"]
                    event = {**event, "data": {**event["data"], "review_id": review_id}}
                    with Session(engine) as db:
                        row = db.get(Review, review_id)
                        if row is not None:
                            row.run_id = top_run
                            db.add(row)
                            db.commit()
                yield event
        finally:
            LIVE_REVIEWS.discard(review_id)
            with Session(engine) as db:
                row = db.get(Review, review_id)
                if row is not None and row.status == "running":
                    row.status = "failed"
                    db.add(row)
                    db.commit()

    return _stream(events(), headers={"X-Review-Id": str(review_id)})


# ---------------------------------------------------------------- check-in


@router.post("/projects/{project_id}/checkin")
async def checkin_now(
    project_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    project = get_project_for_user(project_id, session, user)
    if llm.has_live_llm(session, user.id):  # the template-only check-in costs nothing: never limited
        enforce_run_limits(session, project.id, user, "mentor", get_settings().nudge_max_tokens)
    nudge = await run_checkin(session, project, user_id=user.id)
    return {
        "id": nudge.id,
        "project_id": nudge.project_id,
        "kind": nudge.kind,
        "health": nudge.health,
        "title": nudge.title,
        "body": nudge.body,
        "data": nudge.data,
        "read": nudge.read,
        "created_at": _iso(nudge.created_at),
    }


# ---------------------------------------------------------------- runs and traces


@router.get("/projects/{project_id}/runs")
def project_runs(
    project_id: int,
    include_children: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    project = get_project_for_user(project_id, session, user)
    query = select(AgentRun).where(AgentRun.project_id == project.id)
    if not include_children:
        query = query.where(col(AgentRun.parent_run_id).is_(None))
    runs = session.exec(query.order_by(col(AgentRun.id).desc()).limit(limit)).all()
    tree = _descendants(session, [r.id for r in runs if r.id is not None])
    return [run_dict(r, tree.get(r.id or 0)) for r in runs]


@router.get("/runs/{run_id}")
def get_run(
    run_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    run = _load_run(session, run_id, user)
    steps = session.exec(
        select(AgentStep).where(AgentStep.run_id == run.id).order_by(col(AgentStep.idx))
    ).all()
    descendants = _descendants(session, [run_id])[run_id]
    children = [c for c in descendants if c.parent_run_id == run_id]
    return {
        **run_dict(run, descendants),
        "steps": [step_dict(s) for s in steps],
        "children": [run_dict(c) for c in children],
    }


def replay_events(run: AgentRun, steps: list[AgentStep]) -> list[dict[str, Any]]:
    """Rebuild the SSE event sequence of a finished (or running) run from its stored steps."""
    tag = {"agent": run.agent, "run_id": run.id}
    events: list[dict[str, Any]] = [
        {
            "type": "run_started",
            "data": {
                "run_id": run.id,
                "agent": run.agent,
                "model": run.model,
                "parent_run_id": run.parent_run_id,
            },
        }
    ]
    for step in steps:
        p = step.payload or {}
        if step.type == "thinking":
            data = {"text": p.get("text", "")}
        elif step.type == "text":
            data = {"delta": p.get("text", "")}
        elif step.type == "tool_call":
            data = {"step_id": step.id, "tool": step.tool, "input": p.get("input", {})}
        elif step.type == "tool_result":
            data = {
                "step_id": p.get("call_step_id"),
                "tool": step.tool,
                "ok": p.get("ok"),
                "summary": p.get("summary"),
                "output": p.get("output"),
            }
        elif step.type in ("delegate", "proposal", "error", "fallback"):
            data = dict(p)
        else:
            continue
        events.append({"type": step.type, "data": {**data, **tag}})
    events.append(
        {
            "type": "usage",
            "data": {
                "input_tokens": run.input_tokens,
                "output_tokens": run.output_tokens,
                "cache_read_tokens": run.cache_read_tokens,
                "cache_write_tokens": run.cache_write_tokens,
                "cost_usd": run.cost_usd,
                **tag,
            },
        }
    )
    if run.status != "running":
        events.append(
            {
                "type": "run_finished",
                "data": {
                    "run_id": run.id,
                    "status": run.status,
                    "final_text": run.final_text,
                    "error": run.error,
                    **tag,
                },
            }
        )
    return events


@router.get("/runs/{run_id}/events")
async def run_events(
    run_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
) -> EventSourceResponse:
    run = _load_run(session, run_id, user)
    steps = list(
        session.exec(select(AgentStep).where(AgentStep.run_id == run.id).order_by(col(AgentStep.idx))).all()
    )
    replay = replay_events(run, steps)

    async def events() -> AsyncIterator[dict[str, Any]]:
        for event in replay:
            yield event

    return _stream(events())


# ---------------------------------------------------------------- admin: agents and tools


@router.get("/admin/agents")
def admin_agents(
    session: Session = Depends(get_session), user: User = Depends(require_role(Role.faculty, Role.admin))
) -> list[dict[str, Any]]:
    order = {key: i for i, key in enumerate(load_seed_agents())}
    configs = session.exec(select(AgentConfig)).all()
    return [config_dict(c) for c in sorted(configs, key=lambda c: (order.get(c.key, 99), c.key))]


@router.put("/admin/agents/{key}")
def update_agent(
    key: str,
    body: AgentConfigUpdate,
    session: Session = Depends(get_session),
    user: User = Depends(require_role(Role.faculty, Role.admin)),
) -> dict[str, Any]:
    cfg = session.get(AgentConfig, key)
    if cfg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    problems: list[str] = []
    if body.model is not None and body.model not in ALLOWED_MODELS:
        problems.append(f"model must be one of {', '.join(ALLOWED_MODELS)}")
    if body.effort is not None and body.effort not in EFFORTS:
        problems.append(f"effort must be one of {', '.join(EFFORTS)}")
    if body.tools is not None:
        unknown = sorted(set(body.tools) - set(all_tools()))
        if unknown:
            problems.append(f"unknown tools: {', '.join(unknown)}")
    if body.system_prompt is not None and not body.system_prompt.strip():
        problems.append("system_prompt must not be blank")
    if problems:
        raise HTTPException(422, "; ".join(problems))
    if body.system_prompt is not None:
        cfg.system_prompt = body.system_prompt.strip()
    if body.model is not None:
        cfg.model = body.model
    if body.effort is not None:
        cfg.effort = body.effort
    if body.tools is not None:
        cfg.tools = list(dict.fromkeys(body.tools))
    if body.max_steps is not None:
        cfg.max_steps = body.max_steps
    if body.enabled is not None:
        cfg.enabled = body.enabled
    cfg.updated_at = utcnow()
    session.add(cfg)
    session.commit()
    session.refresh(cfg)
    return config_dict(cfg)


@router.post("/admin/agents/{key}/reset")
def reset_agent_config(
    key: str,
    session: Session = Depends(get_session),
    user: User = Depends(require_role(Role.admin)),
) -> dict[str, Any]:
    if key not in load_seed_agents():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    try:
        return config_dict(reset_agent(session, key))
    except (ValueError, OSError, yaml.YAMLError) as exc:  # agents.yaml is invalid or unreadable
        raise HTTPException(422, f"agents.yaml is invalid, so nothing was reset: {exc}") from exc


@router.get("/admin/tools")
def admin_tools(user: User = Depends(require_role(Role.faculty, Role.admin))) -> list[dict[str, Any]]:
    return list_tools()


# ---------------------------------------------------------------- usage statistics


@router.get("/stats/usage")
def usage_stats(
    days: int = Query(default=30, ge=1, le=366),
    session: Session = Depends(get_session),
    user: User = Depends(require_role(Role.faculty, Role.admin)),
) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    query = select(AgentRun).where(AgentRun.started_at >= since)
    demo_projects = select(Project.id).where(col(Project.owner_id).in_(public_demo.demo_owner_ids()))
    if public_demo.is_demo_user(user):  # the demo faculty sees the demo workspace's runs only
        query = query.where(col(AgentRun.project_id).in_(demo_projects))
    else:  # the demo's recorded runs were not paid for by this server: real usage leaves them out
        query = query.where(
            or_(col(AgentRun.project_id).is_(None), col(AgentRun.project_id).not_in(demo_projects))
        )
    runs = session.exec(query).all()

    def blank() -> dict[str, Any]:
        return {
            "runs": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "cost_usd": 0.0,
        }

    by_day: dict[tuple[str, str], dict[str, Any]] = defaultdict(blank)
    by_agent: dict[str, dict[str, Any]] = defaultdict(blank)
    totals = blank()
    for run in runs:
        started = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=UTC)
        for bucket in (by_day[(started.date().isoformat(), run.agent)], by_agent[run.agent], totals):
            bucket["runs"] += 1
            bucket["input_tokens"] += run.input_tokens
            bucket["output_tokens"] += run.output_tokens
            bucket["cache_read_tokens"] += run.cache_read_tokens
            bucket["cache_write_tokens"] += run.cache_write_tokens
            bucket["cost_usd"] += run.cost_usd
    for bucket in [*by_day.values(), *by_agent.values(), totals]:
        bucket["cost_usd"] = round(bucket["cost_usd"], 6)
    return {
        "days": days,
        "by_day": [{"day": d, "agent": a, **v} for (d, a), v in sorted(by_day.items())],
        "by_agent": [{"agent": a, **v} for a, v in sorted(by_agent.items())],
        "totals": totals,
    }
