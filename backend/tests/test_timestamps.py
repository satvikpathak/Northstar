"""Every timestamp leaves the API as UTC with an offset, also when SQLite returns it without one."""

from datetime import UTC, datetime

from sqlmodel import Session

from app.db import engine
from app.models import AgentRun, ChatMessage


def _is_utc(value: str) -> bool:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is not None and (
        value.endswith("Z") or value.endswith("+00:00")
    )


def test_reloaded_rows_are_timezone_aware(project):
    with Session(engine) as db:
        run = AgentRun(
            project_id=project.id, agent="mentor", task="t", started_at=datetime(2026, 3, 1, 9, 30)
        )
        db.add(run)
        db.commit()
        run_id = run.id
    with Session(engine) as db:
        loaded = db.get(AgentRun, run_id)
        assert loaded.started_at == datetime(2026, 3, 1, 9, 30, tzinfo=UTC)


def test_rest_and_agent_routes_serialise_utc(client, session, project, student):
    session.add(ChatMessage(project_id=project.id, role="user", content="hi"))
    session.add(AgentRun(project_id=project.id, agent="mentor", task="t", finished_at=datetime.now(UTC)))
    session.commit()
    detail = client.get(f"/api/projects/{project.id}", headers=student.headers).json()
    assert _is_utc(detail["created_at"]) and _is_utc(detail["updated_at"])
    chat = client.get(f"/api/projects/{project.id}/chat", headers=student.headers).json()
    assert _is_utc(chat[0]["created_at"])
    run = client.get(f"/api/projects/{project.id}/runs", headers=student.headers).json()[0]
    assert _is_utc(run["started_at"]) and _is_utc(run["finished_at"])
