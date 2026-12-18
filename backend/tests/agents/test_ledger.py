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
from app.models import ModelCallLedger, User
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
    assert row.reserved_usd > 0.32  # 16k output tokens at $20/M alone is $0.32
    assert row.actual_usd == row.reserved_usd
    assert global_cost_today(session) == pytest.approx(row.reserved_usd)


async def test_a_completed_call_is_settled_to_its_real_cost(session, project):
    fake = FakeAnthropic(turn(text("Short."), usage=(1000, 100, 0, 0)))
    runtime = AgentRuntime(client_factory=lambda: fake)
    [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled" and row.actual_usd == pytest.approx((1000 * 4 + 100 * 20) / 1e6)
    assert row.project_id == project.id and row.run_id is not None and row.model == "claude-opus-5-5"


def _api_error(kind, retries=0):
    import anthropic
    import httpx

    # The SDK numbers each attempt in this header; a retried request may follow attempts the API processed.
    req = httpx.Request(
        "POST", "https://api.anthropic.com/v1/messages", headers={"x-stainless-retry-count": str(retries)}
    )
    if kind == "connection":
        return anthropic.APIConnectionError(request=req)
    if kind == "timeout":
        return anthropic.APITimeoutError(request=req)
    status, cls = {
        400: (400, anthropic.BadRequestError),
        401: (401, anthropic.AuthenticationError),
        429: (429, anthropic.RateLimitError),
        529: (529, anthropic.InternalServerError),
        500: (500, anthropic.InternalServerError),
    }[kind]
    return cls("error", response=httpx.Response(status, request=req), body=None)


@pytest.mark.parametrize("kind", [400, 401, 429])
async def test_a_definite_rejection_when_opening_is_not_charged(session, project, kind):
    runtime = AgentRuntime(client_factory=lambda: FakeAnthropic(_api_error(kind)))
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled" and row.actual_usd == 0.0


async def test_a_refusal_after_an_sdk_retry_keeps_the_reservation(session, project):
    # The SDK retries a 529 or a timeout by itself; a 429 on the retry hides an earlier attempt that may
    # have been processed, so the call is not treated as free.
    runtime = AgentRuntime(client_factory=lambda: FakeAnthropic(_api_error(429, retries=1)))
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.actual_usd == row.reserved_usd > 0.3


@pytest.mark.parametrize("kind", ["connection", "timeout", 500, 529])
async def test_an_ambiguous_failure_when_opening_keeps_the_reservation(session, project, kind):
    # A dropped connection, a timeout or a server error may come after the API processed the request.
    runtime = AgentRuntime(client_factory=lambda: FakeAnthropic(_api_error(kind)))
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled" and row.actual_usd == row.reserved_usd > 0.3


def test_the_ledger_keeps_no_content():
    columns = set(ModelCallLedger.model_fields)
    assert columns == {
        "id", "created_at", "kind", "user_id", "project_id", "run_id", "model", "status",
        "reserved_usd", "actual_usd", "own_key",  # own_key: paid by the user key (a flag)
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


def test_a_call_for_a_deleted_account_is_recorded_without_the_user(session):
    """A run still streaming while its user deletes the account must not write the old user id back."""
    alive = User(email="alive@uni.edu", name="Alive", password_hash="x")
    session.add(alive)
    session.commit()
    engine = session.get_bind()
    gone_id = alive.id + 100  # no such account
    kept, _ = spend_ledger.reserve(engine, model="m", amount=0.01, project_id=None, user_id=alive.id)
    dropped, _ = spend_ledger.reserve(engine, model="m", amount=0.01, project_id=None, user_id=gone_id)
    assert spend_ledger.claim_run_slot(engine, user_id=gone_id, project_id=None) is None
    session.expire_all()
    assert session.get(ModelCallLedger, kept).user_id == alive.id
    assert session.get(ModelCallLedger, dropped).user_id is None
    starts = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "run_start")).all()
    assert [r.user_id for r in starts] == [None]


# ---------------------------------------------------------------- round 3


def _spend(project_id, usd):
    return ModelCallLedger(
        kind="call", project_id=project_id, status="settled", model="m", reserved_usd=usd, actual_usd=usd
    )


def test_a_run_without_room_for_its_first_call_is_refused_before_it_starts(
    client, session, project, student, monkeypatch
):
    # $4.80 of the project's $5.00 is spent; the mentor's first call reserves at least $0.32 (16k output
    # tokens at $20/M), so the run could not make one call: 429 up front, not a stream that fails at once.
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_global", 0)
    session.add(_spend(project.id, 4.8))
    session.commit()
    fake = FakeAnthropic(turn(text("never")))
    llm.set_client_factory(lambda: fake)
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert res.status_code == 429
    assert "This project has used its daily AI budget" in res.json()["detail"]
    assert fake.messages.calls == []
    assert session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "run_start")).all() == []
    assert client.get(f"/api/projects/{project.id}/chat", headers=auth(student)).json() == []


def test_the_global_cap_refuses_a_run_that_cannot_fit_its_first_call(client, session, project, student):
    session.add(_spend(None, 2.8))  # $2.80 + at least $0.32 > $3.00
    session.commit()
    llm.set_client_factory(lambda: FakeAnthropic(turn(text("never"))))
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert res.status_code == 429 and "all projects" in res.json()["detail"]


class _DroppedAfterOpen:
    """A stream the API accepted (opened) that then fails before the first event."""

    def __init__(self, error):
        self.error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise self.error


class _DroppingClient:
    def __init__(self, error):
        stream = lambda **kwargs: _DroppedAfterOpen(error)  # noqa: E731
        self.messages = type("M", (), {"stream": staticmethod(stream)})()
        self.beta = type("B", (), {"messages": self.messages})()


async def test_an_error_after_the_api_accepted_the_call_keeps_the_reservation(session, project):
    import anthropic
    import httpx

    error = anthropic.APIConnectionError(
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    )
    runtime = AgentRuntime(client_factory=lambda: _DroppingClient(error))
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled" and row.actual_usd == row.reserved_usd > 0.32


def test_a_failed_lock_releases_the_connection_and_the_process_lock(tmp_path, monkeypatch):
    path = tmp_path / "busy.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 0.1})
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_global", 3.0)
    holder = engine.raw_connection()
    holder.execute("BEGIN IMMEDIATE")  # another process holds the write lock
    try:
        with pytest.raises(Exception, match="locked"):
            spend_ledger.reserve(engine, model="m", amount=0.5, project_id=None, user_id=None)
        assert engine.pool.checkedout() == 1  # only the holder; the ledger's connection went back
        assert not spend_ledger._PROCESS_LOCK.locked()
    finally:
        holder.rollback()
        holder.close()


async def test_the_runtime_reserves_and_settles_on_a_file_database(tmp_path):
    from datetime import date

    from app.models import Project, User

    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        user = User(email="f@uni.test", name="F", password_hash="x")
        s.add(user)
        s.commit()
        p = Project(
            owner_id=user.id, title="t", idea="i", start_date=date(2026, 1, 5), deadline=date(2026, 4, 1)
        )
        s.add(p)
        s.commit()
        pid, uid = p.id, user.id
    fake = FakeAnthropic(
        turn(tool_use("get_project_state", {}), stop="tool_use", usage=(1000, 10, 0, 0)),
        turn(text("Done."), usage=(1000, 10, 0, 0)),
    )
    runtime = AgentRuntime(session_factory=lambda: Session(engine), client_factory=lambda: fake)
    events = [e async for e in runtime.run("mentor", project_id=pid, task="hi", user_id=uid)]
    assert events[-1]["data"]["status"] == "done"
    with Session(engine) as s:
        rows = s.exec(select(ModelCallLedger).order_by(ModelCallLedger.id)).all()
    # The route claims the hourly slot (claim_run_slot); the runtime writes only its calls.
    assert [(r.kind, r.status) for r in rows] == [("call", "settled"), ("call", "settled")]
    assert sum(r.actual_usd for r in rows) == pytest.approx(2 * (1000 * 4 + 10 * 20) / 1e6)


def test_the_ledger_is_backfilled_from_todays_runs_once(session, project, student):
    from app.models import AgentRun

    now = datetime.now(UTC)
    session.add_all(
        [
            AgentRun(
                project_id=project.id, agent="mentor", user_id=student.id, cost_usd=1.25, started_at=now
            ),
            AgentRun(project_id=project.id, agent="mentor", cost_usd=9.0, started_at=now - timedelta(days=2)),
        ]
    )
    session.commit()
    engine = session.get_bind()
    assert spend_ledger.backfill_from_runs(engine) == 2  # today's spend and the last hour's run start
    assert spend_ledger.backfill_from_runs(engine) == 0  # the ledger is no longer empty
    assert global_cost_today(session) == pytest.approx(1.25)
    starts = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "run_start")).all()
    assert [r.user_id for r in starts] == [student.id]


# ---------------------------------------------------------------- round 4


def _file_engine(tmp_path, name="r4.db"):
    engine = create_engine(f"sqlite:///{tmp_path / name}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    return engine


def test_the_input_bound_covers_token_dense_text():
    # Each token is at least one UTF-8 byte, so the byte length is a true upper bound on the input tokens.
    # Characters / 3 undercounted text that tokenizes densely (digits, symbols, non-Latin scripts).
    request = {
        "system": [],
        "messages": [{"role": "user", "content": "7" * 30000 + "龍" * 10000}],
        "max_tokens": 0,
    }
    payload_bytes = 30000 + 3 * 10000
    cost = spend_ledger.worst_case_cost("claude-haiku-5-5", request)
    price = spend_ledger.PRICES["claude-haiku-5-5"]
    assert cost >= payload_bytes * price.cache_write / 1e6


def test_the_reservation_covers_a_refusal_fallback_attempt():
    # Opus 5.5 requests carry server-side fallbacks: a declined attempt and its fallback are both billed.
    request = {"system": [], "messages": [{"role": "user", "content": "hi"}], "max_tokens": 16000}
    cost = spend_ledger.worst_case_cost("claude-opus-5-5", request)
    fallback = max(p.output for p in spend_ledger.FALLBACK_PRICES.values())
    assert cost >= 16000 * (20.0 + fallback) / 1e6
    assert spend_ledger.least_reservation("claude-opus-5-5", 16000) == pytest.approx(
        16000 * (20.0 + fallback) / 1e6
    )


async def test_the_reservation_uses_count_tokens_when_the_client_has_it():
    class Counted:
        input_tokens = 1000

    class Messages:
        calls: list = []

        async def count_tokens(self, **kwargs):
            self.calls.append(kwargs)
            return Counted()

    client = type("C", (), {"messages": Messages()})()
    request = {
        "model": "claude-haiku-5-5",
        "system": [{"type": "text", "text": "s"}],
        "messages": [{"role": "user", "content": "x" * 50000}],
        "max_tokens": 100,
        "thinking": {"type": "adaptive"},
        "cache_control": {"type": "ephemeral"},
    }
    amount = await spend_ledger.reservation(client, "claude-haiku-5-5", request)
    price = spend_ledger.PRICES["claude-haiku-5-5"]
    counted = spend_ledger.counted_bound(1000)
    assert amount == pytest.approx((counted * price.cache_write + 100 * price.output) / 1e6)
    assert counted > 1000  # a safety margin on top of the count
    (call,) = Messages.calls
    assert set(call) == {"model", "system", "messages", "thinking"}  # no output or cache parameters


async def test_a_failing_count_falls_back_to_the_byte_bound():
    class Messages:
        async def count_tokens(self, **kwargs):
            raise RuntimeError("count_tokens unavailable")

    client = type("C", (), {"messages": Messages()})()
    request = {"system": [], "messages": [{"role": "user", "content": "x" * 50000}], "max_tokens": 0}
    amount = await spend_ledger.reservation(client, "claude-haiku-5-5", request)
    assert amount == spend_ledger.worst_case_cost("claude-haiku-5-5", request)


def test_a_call_settling_above_its_reservation_is_logged_and_blocks_the_day(tmp_path, monkeypatch, caplog):
    engine = _file_engine(tmp_path)
    monkeypatch.setattr(get_settings(), "max_daily_cost_usd_global", 3.0)
    entry_id, _ = spend_ledger.reserve(engine, model="m", amount=1.0, project_id=None, user_id=None)
    spend_ledger.settle(engine, entry_id, 3.5)  # the bound was wrong: record the truth and say so
    assert "above its reservation" in caplog.text
    _, problem = spend_ledger.reserve(engine, model="m", amount=0.01, project_id=None, user_id=None)
    assert problem is not None and "all projects" in problem.message


def test_hourly_slots_are_claimed_atomically(tmp_path, monkeypatch):
    engine = _file_engine(tmp_path)
    monkeypatch.setattr(get_settings(), "max_runs_per_hour_per_user", 1)
    with Session(engine) as s:
        s.add(User(id=1, email="one@uni.edu", name="One", password_hash="x"))  # the runs' user exists
        s.commit()
    results = []
    barrier = threading.Barrier(4)

    def attempt():
        barrier.wait()
        results.append(spend_ledger.claim_run_slot(engine, user_id=1, project_id=None))

    threads = [threading.Thread(target=attempt) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r is None for r in results) == 1  # exactly one run admitted
    assert all("hour" in r.message for r in results if r is not None)
    with Session(engine) as s:
        assert len(s.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "run_start")).all()) == 1


def test_concurrent_backfill_copies_each_run_once(tmp_path):
    from app.models import AgentRun

    engine = _file_engine(tmp_path)
    with Session(engine) as s:
        s.add(AgentRun(project_id=None, agent="mentor", cost_usd=1.25))
        s.commit()
    barrier = threading.Barrier(3)
    counts = []

    def start():
        barrier.wait()
        counts.append(spend_ledger.backfill_from_runs(engine))

    threads = [threading.Thread(target=start) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(counts) == [0, 0, 1]
    with Session(engine) as s:
        assert global_cost_today(s) == pytest.approx(1.25)


# ---------------------------------------------------------------- round 5: one logical call, bounded attempts


def _fallback_400(retries=0):
    import anthropic
    import httpx

    req = httpx.Request(
        "POST", "https://api.anthropic.com/v1/messages", headers={"x-stainless-retry-count": str(retries)}
    )
    return anthropic.BadRequestError(
        "fallbacks: this beta is not available", response=httpx.Response(400, request=req), body=None
    )


def test_the_real_client_never_retries_on_its_own(monkeypatch):
    from app.agents import llm

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test-key-not-real")
    monkeypatch.setattr(llm, "_cached", None)
    llm.set_client_factory(None)
    assert llm.get_client().max_retries == 0  # one logical call = at most the attempts it reserved for


async def test_an_overloaded_attempt_is_sent_once_and_keeps_its_reservation(session, project):
    # A real SDK client over a mock transport (no network): with SDK retries on, a 529 followed by a success
    # would have billed two attempts and settled only the second.
    import httpx2 as httpx  # the SDK build here takes httpx2 clients

    from app.agents import llm

    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.path)
        return httpx.Response(
            529, json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}}
        )

    client = llm._build_client(
        "test-key-not-real", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    runtime = AgentRuntime(client_factory=lambda: client)
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    assert sent.count("/v1/messages") == 1  # the message request went out once
    assert sent.count("/v1/messages/count_tokens") == 1  # the count too
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.actual_usd == row.reserved_usd > 0.3


async def test_an_ambiguous_fallback_attempt_is_not_forgotten_by_the_plain_request(session, project):
    # Codex's sequence: an ambiguous beta attempt, the SDK retry gets the "fallbacks" 400, then the plain
    # request gets a first-attempt 401. The beta leg may have been billed, so the call is not free, and the
    # plain request is not sent after a 400 that was not a definite first-attempt rejection.
    fake = FakeAnthropic(_fallback_400(retries=1), _api_error(401))
    runtime = AgentRuntime(client_factory=lambda: fake)
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    assert fake.paths == ["beta"]
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.actual_usd == row.reserved_usd > 0.3


async def test_two_definite_rejections_are_free(session, project):
    fake = FakeAnthropic(_fallback_400(), _api_error(401))
    runtime = AgentRuntime(client_factory=lambda: fake)
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    assert fake.paths == ["beta", "messages"]
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.actual_usd == 0.0


async def test_a_definite_fallback_rejection_then_an_ambiguous_plain_request_keeps_the_reservation(
    session, project
):
    fake = FakeAnthropic(_fallback_400(), _api_error(529))
    runtime = AgentRuntime(client_factory=lambda: fake)
    events = [e async for e in runtime.run("mentor", project_id=project.id, task="hi")]
    assert events[-1]["data"]["status"] == "failed"
    assert fake.paths == ["beta", "messages"]
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.actual_usd == row.reserved_usd > 0.3
