"""Seed the demo with real agent runs, produced by the scripted model (LLM_FAKE=1), never a paid API call.

Without runs the demo shows "0 agent runs" and an empty mentor chat, so the traced runs (the product's core
claim) can't be seen. This plays two mentor conversations through the real runtime: the mentor delegates to
the scope and planner specialists, every step is traced, and the proposals wait for the student.
"""

from __future__ import annotations

import logging

from sqlmodel import Session, select

from app.agents import fake_llm
from app.agents.runtime import AgentRuntime
from app.db import engine
from app.models import AgentRun, ChatMessage, Project, User
from app.seeds.demo import DEMO_STUDENT_EMAIL

log = logging.getLogger(__name__)

DEMO_CHAT = (
    "What should we focus on this week?",
    "Plan our milestones so we hit the deadline",
)


async def seed_demo_runs() -> int:
    """Play each scripted demo question once (scripted model only).

    A question and its reply are stored together after the run, so a crash never leaves half a conversation
    and nothing is ever deleted; a restart plays only the questions not stored yet. Returns the number of
    runs, or 0 when there was nothing to do.
    """
    if not fake_llm.fake_enabled():
        return 0
    with Session(engine) as db:
        # Only the seeded demo student: never touch a real account on a database where LLM_FAKE is on.
        student = db.exec(select(User).where(User.email == DEMO_STUDENT_EMAIL)).first()
        project = db.exec(select(Project).where(Project.owner_id == student.id)).first() if student else None
        if student is None or project is None:
            return 0
        user_id, project_id = student.id, project.id
        asked = set(
            db.exec(
                select(ChatMessage.content).where(
                    ChatMessage.project_id == project_id, ChatMessage.role == "user"
                )
            ).all()
        )
    todo = [m for m in DEMO_CHAT if m not in asked]
    if not todo:
        return 0

    runtime = AgentRuntime()
    history: list[dict[str, str]] = []
    for message in todo:
        top_run: int | None = None
        final_text = ""
        async for event in runtime.run(
            "mentor",
            project_id=project_id,
            task=message,
            trigger="chat",
            history=list(history),
            user_id=user_id,
        ):
            data = event["data"]
            if event["type"] == "run_started" and top_run is None:
                top_run = data["run_id"]
            if event["type"] == "run_finished" and data["run_id"] == top_run:
                final_text = data.get("final_text") or ""
        if not final_text:
            continue  # the run is still traced; the question is retried on the next start
        with Session(engine) as db:
            db.add(ChatMessage(project_id=project_id, role="user", content=message, agent="mentor"))
            db.add(
                ChatMessage(
                    project_id=project_id,
                    role="assistant",
                    content=final_text,
                    agent="mentor",
                    run_id=top_run,
                )
            )
            db.commit()
        history += [{"role": "user", "content": message}, {"role": "assistant", "content": final_text}]

    with Session(engine) as db:
        return len(db.exec(select(AgentRun.id)).all())
