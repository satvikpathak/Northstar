"""Hardening of the public demo: replay limits, the demo project stays the demo's, IP-keyed ML budget."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.config import get_settings
from app.demo import replay_slots
from app.ml import similar
from app.models import Project, ProjectMember, Submission
from app.seeds.loader import seed_checklists
from app.services import public_demo

READ_ONLY_PROJECT = "This project belongs to the public demo and is read-only."


@pytest.fixture
def demo_on(monkeypatch, session):
    monkeypatch.setattr(get_settings(), "public_demo", True)
    seed_checklists(session)
    public_demo.ensure_public_demo(session)
    replay_slots.reset()
    yield session
    replay_slots.reset()


def _session(client, role="student"):
    res = client.post("/api/demo/session", json={"role": role})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _demo_project_id(session) -> int:
    return session.exec(select(Project.id).where(public_demo.demo_projects_clause())).one()


def test_demo_replays_are_limited_per_ip_with_a_friendly_429(demo_on, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_replay_rate_limit_ip", 2)
    headers = _session(client)
    pid = _demo_project_id(demo_on)
    for _ in range(2):
        assert (
            client.post(f"/api/projects/{pid}/chat", json={"message": "Hi"}, headers=headers).status_code
            == 200
        )
    res = client.post(f"/api/projects/{pid}/chat", json={"message": "Hi"}, headers=headers)
    assert res.status_code == 429 and "demo" in res.json()["detail"].lower()
    assert int(res.headers["retry-after"]) > 0


def test_concurrent_replay_streams_are_capped_per_ip_and_overall(monkeypatch):
    replay_slots.reset()
    monkeypatch.setattr(get_settings(), "replay_streams_ip", 2)
    monkeypatch.setattr(get_settings(), "replay_streams_total", 3)
    first, second = replay_slots.acquire("1.1.1.1"), replay_slots.acquire("1.1.1.1")
    assert first and second
    assert replay_slots.acquire("1.1.1.1") is None  # per IP
    assert replay_slots.acquire("2.2.2.2")
    assert replay_slots.acquire("3.3.3.3") is None  # overall
    replay_slots.release("1.1.1.1", first)
    assert replay_slots.acquire("3.3.3.3")
    replay_slots.reset()


def test_an_expired_slot_never_frees_a_newer_stream(monkeypatch):
    replay_slots.reset()
    monkeypatch.setattr(get_settings(), "replay_streams_ip", 1)
    clock = [1000.0]
    monkeypatch.setattr(replay_slots.time, "monotonic", lambda: clock[0])
    old = replay_slots.acquire("1.1.1.1")
    clock[0] += replay_slots.STALE_AFTER_S + 1  # the old stream outlived its slot
    new = replay_slots.acquire("1.1.1.1")
    assert old and new and old != new
    replay_slots.release("1.1.1.1", old)  # the old stream ends late
    assert replay_slots.in_use() == 1  # the new stream keeps its slot
    replay_slots.reset()


def test_a_customized_stock_checklist_is_not_shown_in_the_demo_project(demo_on, client):
    from app.models import Checklist

    pid = _demo_project_id(demo_on)
    project = demo_on.get(Project, pid)
    checklist = demo_on.get(Checklist, project.checklist_id)
    checklist.customized = True
    demo_on.add(checklist)
    demo_on.commit()
    assert client.get(f"/api/projects/{pid}", headers=_session(client)).json()["checklist"] is None


def test_a_full_replay_pool_answers_429_before_the_stream_opens(demo_on, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "replay_streams_total", 0)
    headers = _session(client)
    pid = _demo_project_id(demo_on)
    for url, body in (
        (f"/api/projects/{pid}/chat", {"message": "Hi"}),
        (f"/api/projects/{pid}/agents/scope/run", {"task": "Refine"}),
    ):
        res = client.post(url, json=body, headers=headers)
        assert res.status_code == 429, url
        assert "busy" in res.json()["detail"].lower()


def test_a_finished_replay_gives_its_slot_back(demo_on, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "replay_streams_total", 1)
    headers = _session(client)
    pid = _demo_project_id(demo_on)
    for _ in range(3):
        assert (
            client.post(f"/api/projects/{pid}/chat", json={"message": "Hi"}, headers=headers).status_code
            == 200
        )
    assert replay_slots.in_use() == 0


def test_real_staff_cannot_change_the_demo_project(demo_on, client, faculty, student):
    pid = _demo_project_id(demo_on)
    assert client.get(f"/api/projects/{pid}", headers=faculty.headers).status_code == 200
    writes = [
        ("PATCH", f"/api/projects/{pid}", {"title": "Mine now"}),
        ("POST", f"/api/projects/{pid}/members", {"email": student.user.email}),
        ("POST", f"/api/projects/{pid}/chat", {"message": "Hi"}),
        ("POST", f"/api/projects/{pid}/agents/scope/run", {"task": "Refine"}),
        ("POST", f"/api/projects/{pid}/checkin", None),
        ("DELETE", f"/api/projects/{pid}", None),
    ]
    for method, url, body in writes:
        res = client.request(method, url, json=body, headers=faculty.headers)
        assert res.status_code == 403, (method, url, res.text)
        assert res.json()["detail"] == READ_ONLY_PROJECT
    res = client.post(
        f"/api/projects/{pid}/submissions", data={"kind": "text", "text": "x" * 50}, headers=faculty.headers
    )
    assert res.status_code == 403
    assert demo_on.get(Project, pid) is not None


def test_demo_sessions_never_see_real_members(demo_on, client, student):
    pid = _demo_project_id(demo_on)
    demo_on.add(ProjectMember(project_id=pid, user_id=student.id))  # e.g. added before the guard existed
    demo_on.commit()
    detail = client.get(f"/api/projects/{pid}", headers=_session(client)).json()
    assert student.user.email not in [m["email"] for m in detail["members"]]


def test_the_ml_budget_of_demo_visitors_is_counted_per_ip(demo_on, client, monkeypatch, student):
    monkeypatch.setattr(get_settings(), "local_model_rate_limit_user", 1)
    body = {"text": "Detect pneumonia from chest X-rays with a CNN"}
    assert (
        client.post("/api/ml/research-area", json=body, headers=_session(client, "student")).status_code
        != 429  # checked before the model runs (absent in tests: 503)
    )
    res = client.post("/api/ml/research-area", json=body, headers=_session(client, "faculty"))
    assert res.status_code == 429  # a second demo account from the same IP shares the budget
    assert client.post("/api/ml/research-area", json=body, headers=student.headers).status_code != 429


def test_the_demo_allows_only_the_named_ml_routes():
    assert public_demo.write_allowed("POST", "/api/ml/research-area")
    assert public_demo.write_allowed("POST", "/api/ml/task-types")
    assert not public_demo.write_allowed("POST", "/api/ml/anything-new")


def test_a_reload_removes_the_old_workspace_files(demo_on, tmp_path):
    pid = _demo_project_id(demo_on)
    upload = tmp_path / "old.pdf"
    upload.write_bytes(b"%PDF-1.4")
    sub = demo_on.exec(select(Submission).where(Submission.project_id == pid)).first()
    sub.file_path = str(upload)
    demo_on.add(sub)
    project = demo_on.get(Project, pid)
    project.start_date = date.today() - timedelta(days=30)
    demo_on.add(project)
    demo_on.commit()
    assert public_demo.ensure_public_demo(demo_on) is True
    assert not upload.exists()


def test_real_similarity_and_checkins_leave_the_demo_project_out(demo_on, make_project, student):
    real = make_project(student, title="Pneumonia detection from chest X-rays")
    pid = _demo_project_id(demo_on)
    ids = similar._newest_project_ids(demo_on, 100)
    assert real.id in ids and pid not in ids
    assert pid not in similar.stale_project_ids(demo_on)


def test_scheduled_checkins_skip_the_demo_project(demo_on, monkeypatch):
    import asyncio

    from app.services import scheduler

    seen: list[int] = []

    async def fake_checkin(session, project):
        seen.append(project.id)

    monkeypatch.setattr(scheduler, "run_checkin", fake_checkin)
    monkeypatch.setattr(scheduler, "engine", demo_on.get_bind())
    asyncio.run(scheduler.run_all_checkins())
    assert _demo_project_id(demo_on) not in seen


def _fake_request(ip: str = "203.0.113.7"):
    from starlette.requests import Request

    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": (ip, 1234)})


def test_a_replay_stream_closed_before_it_starts_holds_no_slot(demo_on):
    import asyncio

    from app.api.agents_routes import _replay
    from app.demo import recorded

    demo_user = public_demo.account(demo_on, "student")
    response = _replay(_fake_request(), demo_user, recorded.pick_chat("Hi"))
    asyncio.run(response.body_iterator.aclose())  # the client went away before the first byte
    assert replay_slots.in_use() == 0


def test_a_replay_stream_cancelled_midway_gives_its_slot_back(demo_on):
    import asyncio

    from app.api.agents_routes import _replay
    from app.demo import recorded

    demo_user = public_demo.account(demo_on, "student")

    async def go():
        body = _replay(_fake_request(), demo_user, recorded.pick_chat("Hi")).body_iterator
        await body.__anext__()
        assert replay_slots.in_use() == 1
        await body.aclose()
        assert replay_slots.in_use() == 0  # at once, not when the event loop shuts down

    asyncio.run(go())
    assert replay_slots.in_use() == 0


def test_real_users_without_a_key_never_share_the_demo_replay_pool(
    demo_on, client, monkeypatch, project, student
):
    monkeypatch.setattr(get_settings(), "replay_streams_total", 0)
    monkeypatch.setattr(get_settings(), "demo_replay_rate_limit_ip", 0)
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "Hi"}, headers=student.headers)
    assert res.status_code == 200 and "recorded" in res.text
    assert "demo" not in res.text.lower().split("event: recorded")[0]


def test_refused_demo_requests_do_not_use_up_the_replay_limit(demo_on, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_replay_rate_limit_ip", 1)
    headers = _session(client)
    pid = _demo_project_id(demo_on)
    assert client.post(f"/api/projects/{pid}/checkin", headers=headers).status_code == 403
    assert (
        client.post(f"/api/projects/{pid}/chat", json={"message": "Hi"}, headers=headers).status_code == 200
    )
