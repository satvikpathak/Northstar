"""Spend ledger: daily caps survive deletion, count each call on its own day, charge interrupted calls and
admit concurrent calls only while the cap still holds."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select

from app.agents import llm
from app.agents.runtime import AgentRuntime
from app.config import get_settings
from app.main import app
from app.models import ModelCallLedger
from app.services import spend_ledger
from app.services.usage_limits import global_cost_today, project_cost_today

from .conftest import auth
from .fakes import FakeAnthropic, text, thinking, tool_use, turn

# One call of 1M Opus 5.5 input tokens costs $4.00, above the $3.00 global default.
EXPENSIVE = (1_000_000, 0, 0, 0)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _new_project(client, student, title="Second try"):
    res = client.post(
        "/api/projects",
        json={"title": title, "idea": "x", "start_date": "2026-01-05", "deadline": "2026-04-01"},
        headers=auth(student),
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_deleting_a_project_does_not_reset_the_daily_budget(client, session, project, student, monkeypatch):
    fake = FakeAnthropic(turn(text("Expensive answer."), usage=EXPENSIVE))
    llm.set_client_factory(lambda: fake)
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert res.status_code == 200
    assert client.delete(f"/api/projects/{project.id}", headers=auth(student)).status_code == 204

    assert global_cost_today(session) == pytest.approx(4.0)  # the spend outlives the project and its runs
    other = _new_project(client, student)
    res = client.post(f"/api/projects/{other}/chat", json={"message": "again"}, headers=auth(student))
    assert res.status_code == 429
    assert "all projects" in res.json()["detail"]
    assert len(fake.messages.calls) == 1


def test_deleting_a_project_does_not_reset_the_hourly_run_limit(client, project, student, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_runs_per_hour_per_user", 1)
    llm.set_client_factory(lambda: FakeAnthropic(turn(text("ok"))))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert client.delete(f"/api/projects/{project.id}", headers=auth(student)).status_code == 204
    other = _new_project(client, student)
    res = client.post(f"/api/projects/{other}/chat", json={"message": "again"}, headers=auth(student))
    assert res.status_code == 429
    assert "hour" in res.json()["detail"].lower()


async def test_calls_after_midnight_count_on_the_new_day(session, project, monkeypatch):
    # Turn 1 runs at 23:59:50 and costs $4 on day 1. Turns 2 and 3 run after midnight: turn 2 is admitted
    # (day 2 is empty) and costs $4 on day 2, so turn 3 must be refused although the run began on day 1.
    times = iter(
        [
            datetime(2026, 12, 16, 23, 59, 50, tzinfo=UTC),
            datetime(2026, 12, 17, 0, 0, 10, tzinfo=UTC),
            datetime(2026, 12, 17, 0, 0, 30, tzinfo=UTC),
        ]
    )
    monkeypatch.setattr(spend_ledger, "clock", lambda: next(times))
    fake = FakeAnthropic(
        turn(tool_use("get_project_state", {}), stop="tool_use", usage=EXPENSIVE),
        turn(tool_use("get_project_state", {}), stop="tool_use", usage=EXPENSIVE),
        turn(text("never reached")),
    )
    runtime = AgentRuntime(client_factory=lambda: fake)
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert len(fake.messages.calls) == 2
    assert events[-1]["data"]["status"] == "failed"
    assert "all projects" in events[-1]["data"]["error"]
    day2 = datetime(2026, 12, 17, 12, tzinfo=UTC)
    assert global_cost_today(session, now=day2) == pytest.approx(4.0)
    assert project_cost_today(session, project.id, now=day2) == pytest.approx(4.0)


async def test_an_interrupted_call_is_charged_its_reservation(session, project):
    # The client disconnects while the answer streams: no final message, no usage, but the call was sent.
    fake = FakeAnthropic(turn(thinking("Long reasoning " * 20), text("A long answer " * 50)))
    runtime = AgentRuntime(client_factory=lambda: fake)
    gen = runtime.run("mentor", project_id=project.id, task="hi")
    async for event in gen:
        if event["type"] == "thinking":
            break
    await gen.aclose()

    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled"
    assert row.reserved_usd > 1.0  # 64k output tokens at $20/M alone is $1.28
    assert row.actual_usd == row.reserved_usd
    assert global_cost_today(session) == pytest.approx(row.reserved_usd)


async def test_a_completed_call_is_settled_to_its_real_cost(session, project):
    fake = FakeAnthropic(turn(text("Short."), usage=(1000, 100, 0, 0)))
    runtime = AgentRuntime(client_factory=lambda: fake)
    [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled" and row.actual_usd == pytest.approx((1000 * 4 + 100 * 20) / 1e6)
    assert row.project_id == project.id and row.run_id is not None and row.model == "claude-opus-5-5"


async def test_an_api_error_before_any_output_is_not_charged(session, project):
    import anthropic
    import httpx

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.InternalServerError("overloaded", response=httpx.Response(529, request=req), body=None)
    runtime = AgentRuntime(client_factory=lambda: FakeAnthropic(error))
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled" and row.actual_usd == 0.0


def test_the_ledger_keeps_no_content():
    columns = set(ModelCallLedger.model_fields)
    assert columns == {
        "id", "created_at", "kind", "user_id", "project_id", "run_id", "model", "status",
        "reserved_usd", "actual_usd",
    }  # fmt: skip


@pytest.mark.parametrize("process_lock", [True, False], ids=["process-lock", "database-lock-only"])
def test_concurrent_reservations_never_pass_the_cap(tmp_path, monkeypatch, process_lock):
    """Threads on a file SQLite database race for the last of the budget; the total never exceeds the cap."""
    engine = create_engine(f"sqlite:///{tmp_path / 'ledger.db'}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_global", 3.0)
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_per_project", 0)
    if not process_lock:  # prove the database lock alone serialises (several API processes)
        monkeypatch.setattr(spend_ledger, "_PROCESS_LOCK", _NoLock())
    with Session(engine) as s:
        s.add(ModelCallLedger(kind="call", status="settled", model="m", reserved_usd=2.5, actual_usd=2.5))
        s.commit()

    results: list[int | None] = []
    barrier = threading.Barrier(2)

    def attempt():
        barrier.wait()
        entry_id, _problem = spend_ledger.reserve(engine, model="m", amount=0.375, project_id=None, user_id=1)
        results.append(entry_id)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r is not None for r in results) == [False, True]  # exactly one admitted

    results.clear()
    barrier = threading.Barrier(8)
    with Session(engine) as s:
        s.add(
            ModelCallLedger(kind="call", status="settled", model="m", reserved_usd=-1.375, actual_usd=-1.375)
        )
        # Back to $1.50 spent: room for exactly 4 more reservations of $0.375 (all amounts exact in binary).
        s.commit()
    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r is not None for r in results) == 4
    with Session(engine) as s:
        assert global_cost_today(s) <= 3.0 + 1e-9


class _NoLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_forget_user_keeps_the_spend_but_drops_the_person(session):
    session.add(
        ModelCallLedger(kind="call", user_id=7, status="settled", model="m", reserved_usd=1, actual_usd=1)
    )
    session.add(ModelCallLedger(kind="run_start", user_id=7, model="m"))
    session.commit()
    spend_ledger.forget_user(session, 7)
    rows = session.exec(select(ModelCallLedger)).all()
    assert all(r.user_id is None for r in rows)
    assert global_cost_today(session, now=datetime.now(UTC) + timedelta(seconds=1)) == pytest.approx(1.0)
