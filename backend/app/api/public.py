"""Public, unauthenticated facts for the landing page: what the agents do and the numbers in "Proof".

Everything here is read from the running system (agent config, tool registry, checklists, settings) or from a
file generated at build time (the test count), so nothing on the landing page is typed by hand. Answers are
cached for a minute in-process: the landing page is public, so these must stay cheap.

Privacy: the agents' "recent example" lines come only from projects owned by the demo accounts, never from
another user's project. Scripted runs are never shown: none while the server runs the scripted test model, and
never the demo conversations seeded with it (app/seeds/demo_runs.py).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from sqlmodel import Session, col, select

from app.agents import fake_llm
from app.agents.seed import AGENT_KEYS, load_seed_agents
from app.agents.tools.registry import all_tools
from app.config import get_settings
from app.db import engine
from app.models import AgentConfig, AgentRun, AgentStep, Checklist, Project, User

router = APIRouter(prefix="/api/public", tags=["public"])

BUILD_STATS = Path(__file__).resolve().parent.parent / "build_stats.json"
CACHE_SECONDS = 60
_cache: dict[str, tuple[float, Any]] = {}

AGENT_NAMES = {
    "scope": "Scope Refiner",
    "datasets": "Dataset Scout",
    "planner": "Milestone Planner",
    "reviewer": "Progress Reviewer",
}


def _cached(key: str, build):
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = build()
    _cache[key] = (now, value)
    return value


def clear_cache() -> None:
    _cache.clear()


def _build_stats() -> dict[str, Any] | None:
    try:
        data = json.loads(BUILD_STATS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("tests"), int):
        return None
    return data


def _scripted_model() -> bool:
    return fake_llm.fake_enabled() and not get_settings().is_production


@router.get("/stats")
def public_stats() -> dict[str, Any]:
    def build() -> dict[str, Any]:
        built = _build_stats()
        tools = all_tools()
        with Session(engine) as session:
            checklists = session.exec(select(Checklist)).all()
        return {
            "tests": built["tests"] if built else None,
            "tests_counted_at": built.get("generated_at") if built else None,
            "tools": len(tools),
            "approval_tools": sum(1 for t in tools.values() if t.requires_approval),
            "checklist_items": sum(len(c.items or []) for c in checklists),
            "checklists": len(checklists),
            "runs_per_hour": get_settings().max_runs_per_hour_per_user,
        }

    return _cached("stats", build)


# ---------------------------------------------------------------- agents


def _names(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _project_phrase(project: Project | None) -> str:
    # Never the project's own title: anyone signed in to the demo can type it, and this text is public.
    return ""


def _seeded_script(session: Session, run: AgentRun) -> bool:
    """True for runs the demo seeder played with the scripted model (root task is a seeded question)."""
    from app.seeds.demo_runs import DEMO_CHAT

    root = run
    for _ in range(4):
        if root.parent_run_id is None:
            break
        parent = session.get(AgentRun, root.parent_run_id)
        if parent is None:
            break
        root = parent
    return root.task in DEMO_CHAT


def _example(session: Session, run: AgentRun) -> str | None:
    """One plain sentence for a visitor about what this run did, from its tool calls and results."""
    steps = session.exec(
        select(AgentStep).where(AgentStep.run_id == run.id).order_by(col(AgentStep.idx))
    ).all()
    calls = [s for s in steps if s.type == "tool_call"]
    results = {s.payload.get("call_step_id"): s for s in steps if s.type == "tool_result"}
    ok = [c for c in calls if (results.get(c.id) and results[c.id].payload.get("ok"))]
    project = session.get(Project, run.project_id) if run.project_id else None
    where = _project_phrase(project)

    def inputs(tool: str) -> list[dict[str, Any]]:
        return [c.payload.get("input") or {} for c in ok if c.tool == tool]

    if run.agent == "datasets":
        saved = inputs("save_dataset_candidate")[:2]
        if saved:
            names = _names([str(s.get("name", "")).strip()[:60] for s in saved])
            scores = _names([str(s["fit_score"]) for s in saved if isinstance(s.get("fit_score"), int)])
            fit = f" and scored their fit {scores} out of 100" if scores else ""
            return f"Recent example: found {names}{where}{fit}."
    elif run.agent == "scope":
        for s in inputs("propose_scope")[-1:]:
            n = len(s.get("objectives") or [])
            score = s.get("feasibility_score")
            feas = f", feasibility {score} out of 100" if isinstance(score, int) else ""
            return (
                f"Recent example: proposed a scope with {n} objectives{where}{feas}, for the team to approve."
            )
    elif run.agent == "planner":
        for s in inputs("propose_plan")[-1:]:
            n = len(s.get("milestones") or [])
            return (
                f"Recent example: planned {n} milestones{where}, dated by the scheduler to fit the deadline."
            )
    elif run.agent == "reviewer":
        final = [results[c.id] for c in ok if c.tool == "finalize_review"]
        assessed = len(inputs("assess_item"))
        if final:
            out = final[-1].payload.get("output") or {}
            score = out.get("overall_score")
            if isinstance(score, (int, float)):
                return (
                    f"Recent example: checked {assessed} checklist items in a submission{where}"
                    f" and scored it {score:g} out of 100."
                )
    elif run.agent == "mentor":
        delegated = [AGENT_NAMES.get(str(s.get("agent", "")), "") for s in inputs("delegate")]
        delegated = list(dict.fromkeys(d for d in delegated if d))
        if delegated:
            names = _names(delegated)
            return f"Recent example: passed a team's request to the {names} and explained the result{where}."
    return None


@router.get("/agents")
def public_agents() -> dict[str, Any]:
    def build() -> dict[str, Any]:
        from app.seeds.demo import DEMO_USERS

        seeds = load_seed_agents()
        tools = all_tools()
        with Session(engine) as session:
            configs = {c.key: c for c in session.exec(select(AgentConfig)).all()}
            demo_ids = session.exec(
                select(User.id).where(col(User.email).in_([e for e, _, _ in DEMO_USERS]))
            ).all()
            demo_projects = (
                session.exec(select(Project.id).where(col(Project.owner_id).in_(demo_ids))).all()
                if demo_ids
                else []
            )
            agents = []
            for key in AGENT_KEYS:
                cfg = configs.get(key)
                seed = seeds[key]
                if cfg is not None and not cfg.enabled:
                    continue
                example = None
                # Examples only on a demo stack (demo seeding on, never in production): the demo accounts are
                # real seeded accounts there, and nobody can register one of their emails to plant text here.
                demo_stack = get_settings().seed_demo and not get_settings().is_production
                if demo_projects and demo_stack and not _scripted_model():
                    runs = session.exec(
                        select(AgentRun)
                        .where(
                            AgentRun.agent == key,
                            AgentRun.status == "done",
                            col(AgentRun.project_id).in_(demo_projects),
                        )
                        .order_by(col(AgentRun.finished_at).desc(), col(AgentRun.id).desc())
                        .limit(20)
                    ).all()
                    for run in runs:
                        if _seeded_script(session, run):
                            continue
                        example = _example(session, run)
                        if example:
                            break
                agent_tools = cfg.tools if cfg else seed["tools"]
                agents.append(
                    {
                        "key": key,
                        "name": cfg.name if cfg else seed["name"],
                        "tagline": seed.get("tagline", ""),
                        "does": seed.get("does", ""),
                        "approval": any(tools[t].requires_approval for t in agent_tools if t in tools),
                        "example": example,
                    }
                )
        return {"count": len(agents), "agents": agents}

    return _cached("agents", build)
