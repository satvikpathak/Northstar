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
    """Play the demo chat once (scripted model only) until the demo project has a reply. Returns the run
    count, or 0 when there was nothing to do."""
    if not fake_llm.fake_enabled():
        return 0
    with Session(engine) as db:
        # Only the seeded demo student: never touch a real account on a database where LLM_FAKE is on.
        student = db.exec(select(User).where(User.email == DEMO_STUDENT_EMAIL)).first()
        project = db.exec(select(Project).where(Project.owner_id == student.id)).first() if student else None
        if student is None or project is None:
            return 0
        user_id, project_id = student.id, project.id
        chat = db.exec(select(ChatMessage).where(ChatMessage.project_id == project_id)).all()
        if any(m.role == "assistant" for m in chat):
            return 0  # seeded already (or the student has chatted): leave the conversation alone
        # A start that crashed mid-chat left a scripted question without a reply: remove those and replay.
        for message in chat:
            if message.role == "user" and message.content in DEMO_CHAT:
                db.delete(message)
        db.commit()

    runtime = AgentRuntime()
    history: list[dict[str, str]] = []
    for message in DEMO_CHAT:
        with Session(engine) as db:
            db.add(ChatMessage(project_id=project_id, role="user", content=message, agent="mentor"))
            db.commit()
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
        if final_text:
            with Session(engine) as db:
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
