import json

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.agents import llm
from app.main import app
from app.models import AgentConfig, AgentRun, ChatMessage, Review

from .conftest import auth, make_user
from .fakes import FakeAnthropic, text, thinking, tool_use, turn


@pytest.fixture
def client():
    with TestClient(app) as c:  # lifespan seeds the agent configs
        yield c


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for chunk in body.replace("\r\n", "\n").split("\n\n"):
        name, data = None, []
        for line in chunk.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if name:
            events.append((name, json.loads("\n".join(data))))
    return events


def use_fake(*turns):
    fake = FakeAnthropic(*turns)
    llm.set_client_factory(lambda: fake)
    return fake


def test_chat_streams_events_in_order_and_stores_messages(client, session, project, student):
    fake = use_fake(
        turn(thinking("Check the project."), tool_use("get_project_state", {}), stop="tool_use"),
        turn(text("You have 70 days left. Start with the data.")),
    )
    res = client.post(
        f"/api/projects/{project.id}/chat", json={"message": "What next?"}, headers=auth(student)
    )
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(res.text)
    names = [n for i, (n, _) in enumerate(events) if i == 0 or events[i - 1][0] != n]  # collapse deltas
    assert names == [
        "run_started",
        "thinking",
        "usage",
        "tool_call",
        "tool_result",
        "text",
        "usage",
        "run_finished",
    ]
    assert events[-1][1]["status"] == "done"
    messages = client.get(f"/api/projects/{project.id}/chat", headers=auth(student)).json()
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "What next?"),
        ("assistant", "You have 70 days left. Start with the data."),
    ]
    assert messages[1]["run_id"] == events[0][1]["run_id"]

    use_fake(turn(text("Second answer.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "And then?"}, headers=auth(student))
    assert len(fake.messages.calls) == 2  # first fake fully consumed


def test_chat_passes_recent_history(client, project, student):
    use_fake(turn(text("First.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "one"}, headers=auth(student))
    fake = use_fake(turn(text("Second.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "two"}, headers=auth(student))
    sent = fake.messages.calls[0]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"] == "one" and sent[1]["content"] == "First."
    assert sent[2]["content"].endswith("two")


def test_chat_without_api_key_reports_error(client, project, student, monkeypatch):
    llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", None)
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    events = parse_sse(res.text)
    assert [n for n, _ in events] == ["run_started", "error", "run_finished"]
    assert "ANTHROPIC_API_KEY is not set" in events[1][1]["message"]
    history = client.get(f"/api/projects/{project.id}/chat", headers=auth(student)).json()
    # A failed run still answers the student's message, with the reason, linked to the failed run.
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert "could not answer" in history[1]["content"]
    assert "ANTHROPIC_API_KEY is not set" in history[1]["content"]
    assert history[1]["run_id"] == events[0][1]["run_id"]


def test_chat_refusal_still_gets_an_assistant_reply(client, project, student):
    use_fake(turn(stop="refusal"))
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    finished = parse_sse(res.text)[-1][1]
    assert finished["status"] == "refused"
    history = client.get(f"/api/projects/{project.id}/chat", headers=auth(student)).json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert "declined" in history[1]["content"]

    # The failure notice is not replayed to the model as an assistant turn on the next message.
    fake = use_fake(turn(text("Hello again.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "hello?"}, headers=auth(student))
    (call,) = fake.messages.calls[-1:]
    assert [m["role"] for m in call["messages"]] == ["user"]
    assert "declined" not in json.dumps(call["messages"])


def test_chat_run_with_no_text_gets_a_plain_failure_reply(client, project, student):
    use_fake(turn())  # end_turn with no text at all
    client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    history = client.get(f"/api/projects/{project.id}/chat", headers=auth(student)).json()
    assert history[1]["content"] == "Sorry, I could not answer this time (the run failed). Please try again."
    assert history[1]["synthetic"] is True and history[0]["synthetic"] is False

    # The run itself ended "done", so only the explicit marker keeps the notice out of the model's history.
    fake = use_fake(turn(text("Hello again.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "hello?"}, headers=auth(student))
    (call,) = fake.messages.calls
    assert [m["role"] for m in call["messages"]] == ["user"]
    assert "could not answer" not in json.dumps(call["messages"])
    assert call["messages"][0]["content"].startswith("hi")  # the earlier user message is still there


def test_real_assistant_replies_stay_in_the_model_history(client, project, student):
    use_fake(turn(text("First answer.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    fake = use_fake(turn(text("Second answer.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "more"}, headers=auth(student))
    (call,) = fake.messages.calls
    assert [m["role"] for m in call["messages"]] == ["user", "assistant", "user"]
    assert call["messages"][1]["content"] == "First answer."


def test_project_access_is_enforced(client, session, project):
    outsider = make_user(session, "eve@uni.test")
    res = client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(outsider))
    assert res.status_code == 404
    assert client.get(f"/api/projects/{project.id}/runs", headers=auth(outsider)).status_code == 404
    assert client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}).status_code == 401


def test_chat_and_run_validation(client, project, student):
    h = auth(student)
    assert client.post(f"/api/projects/{project.id}/chat", json={"message": ""}, headers=h).status_code == 422
    res = client.post(
        f"/api/projects/{project.id}/chat", json={"message": "x", "agent": "reviewer"}, headers=h
    )
    assert res.status_code == 422
    assert (
        client.post(f"/api/projects/{project.id}/agents/ghost/run", json={"task": "x"}, headers=h).status_code
        == 404
    )
    res = client.post(f"/api/projects/{project.id}/agents/reviewer/run", json={"task": "x"}, headers=h)
    assert res.status_code == 422


def test_specialist_run_endpoint(client, session, project, student):
    use_fake(turn(text("Here are three datasets.")))
    res = client.post(
        f"/api/projects/{project.id}/agents/datasets/run", json={"task": "Find data"}, headers=auth(student)
    )
    events = parse_sse(res.text)
    assert events[0] == ("run_started", events[0][1]) and events[0][1]["agent"] == "datasets"
    run = session.get(AgentRun, events[0][1]["run_id"])
    assert run.trigger == "api" and run.status == "done"


def test_review_endpoint_links_review_and_run(client, session, project, submission, student, checklist):
    use_fake(
        turn(
            tool_use(
                "assess_item",
                {
                    "item_id": "problem",
                    "status": "met",
                    "score": 1,
                    "evidence": "reviews are noisy",
                    "feedback": "Clear.",
                },
            ),
            tool_use(
                "assess_item",
                {
                    "item_id": "data",
                    "status": "partial",
                    "score": 0.5,
                    "evidence": "We will use the IMDB dataset",
                    "feedback": "Add licence.",
                },
            ),
            tool_use(
                "assess_item",
                {
                    "item_id": "tests",
                    "status": "na",
                    "score": 0,
                    "evidence": "",
                    "feedback": "Final stage only.",
                },
            ),
            stop="tool_use",
        ),
        turn(
            tool_use(
                "finalize_review",
                {
                    "summary": "Good start.",
                    "verdict": "Needs work",
                    "strengths": ["Clear"],
                    "next_actions": ["Add licence"],
                    "schedule_status": "on_track",
                },
            ),
            stop="tool_use",
        ),
        turn(text("Score 83.3/100.")),
    )
    res = client.post(
        f"/api/projects/{project.id}/submissions/{submission.id}/review", json={}, headers=auth(student)
    )
    assert res.status_code == 200
    events = parse_sse(res.text)
    started = events[0][1]
    review = session.get(Review, int(res.headers["x-review-id"]))
    assert started["review_id"] == review.id
    session.refresh(review)
    assert review.status == "done" and review.run_id == started["run_id"]
    assert review.overall_score == pytest.approx(83.3)  # (2*1 + 1*0.5) / 3, tests item na
    run = session.get(AgentRun, started["run_id"])
    assert run.trigger == "review" and run.agent == "reviewer"


def test_review_endpoint_marks_failed_reviews(client, session, project, submission, student):
    use_fake(turn(text("I give up.")))
    res = client.post(f"/api/projects/{project.id}/submissions/{submission.id}/review", headers=auth(student))
    review = session.get(Review, int(res.headers["x-review-id"]))
    session.refresh(review)
    assert review.status == "failed"
    h = auth(student)
    assert client.post(f"/api/projects/{project.id}/submissions/999/review", headers=h).status_code == 404
    res = client.post(
        f"/api/projects/{project.id}/submissions/{submission.id}/review",
        json={"checklist_id": 999},
        headers=h,
    )
    assert res.status_code == 404


def test_checkin_endpoint(client, project, student, monkeypatch):
    llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", None)
    monkeypatch.setattr(llm.get_settings(), "github_token", None)

    async def no_commits(url, since):
        return 3

    monkeypatch.setattr("app.services.checkin.commits_since", no_commits)
    res = client.post(f"/api/projects/{project.id}/checkin", headers=auth(student))
    assert res.status_code == 200
    body = res.json()
    assert body["health"] == "on_track" and body["data"]["source"] == "template"
    assert "3 commits" in body["body"]


def test_runs_and_trace_endpoints(client, session, project, student):
    use_fake(
        turn(
            tool_use("delegate", {"agent": "scope", "task": "Scope it"}),
            stop="tool_use",
            usage=(100, 10, 0, 0),
        ),
        turn(text("Scope done."), usage=(50, 5, 0, 0)),
        turn(text("All set."), usage=(80, 8, 0, 0)),
    )
    events = parse_sse(
        client.post(f"/api/projects/{project.id}/chat", json={"message": "scope"}, headers=auth(student)).text
    )
    parent_id = events[0][1]["run_id"]
    runs = client.get(f"/api/projects/{project.id}/runs", headers=auth(student)).json()
    assert [r["id"] for r in runs] == [parent_id]  # children are nested, not listed
    (child_id,) = runs[0]["child_run_ids"]
    assert runs[0]["total_tokens"] == 100 + 10 + 80 + 8 + 50 + 5
    assert runs[0]["total_cost_usd"] > runs[0]["cost_usd"]
    every = client.get(f"/api/projects/{project.id}/runs?include_children=true", headers=auth(student)).json()
    assert {r["id"] for r in every} == {parent_id, child_id}

    trace = client.get(f"/api/runs/{parent_id}", headers=auth(student)).json()
    assert [s["type"] for s in trace["steps"]] == ["tool_call", "delegate", "tool_result", "text"]
    assert trace["children"][0]["id"] == child_id and trace["children"][0]["agent"] == "scope"

    replay = parse_sse(client.get(f"/api/runs/{parent_id}/events", headers=auth(student)).text)
    assert [n for n, _ in replay] == [
        "run_started",
        "tool_call",
        "delegate",
        "tool_result",
        "text",
        "usage",
        "run_finished",
    ]
    assert replay[1][1]["step_id"] == replay[3][1]["step_id"]

    outsider = make_user(session, "mallory@uni.test")
    assert client.get(f"/api/runs/{parent_id}", headers=auth(outsider)).status_code == 404
    assert client.get("/api/runs/99999", headers=auth(student)).status_code == 404


def test_admin_agents_list_update_validate_and_reset(client, session, project, student, faculty, admin):
    assert client.get("/api/admin/agents", headers=auth(student)).status_code == 403  # prompts are staff-only
    agents = client.get("/api/admin/agents", headers=auth(faculty)).json()
    assert [a["key"] for a in agents] == ["mentor", "scope", "datasets", "planner", "reviewer"]

    url = "/api/admin/agents/planner"
    assert client.put(url, json={"effort": "low"}, headers=auth(student)).status_code == 403
    bad = client.put(
        url, json={"model": "gpt-4o", "effort": "extreme", "tools": ["rm_rf"]}, headers=auth(faculty)
    )
    assert bad.status_code == 422
    detail = bad.json()["detail"]
    assert (
        "model must be one of" in detail
        and "effort must be one of" in detail
        and "unknown tools: rm_rf" in detail
    )
    assert client.put(url, json={"max_steps": 0}, headers=auth(faculty)).status_code == 422
    assert client.put(url, json={"system_prompt": "   "}, headers=auth(faculty)).status_code == 422
    assert client.put("/api/admin/agents/ghost", json={}, headers=auth(faculty)).status_code == 404

    ok = client.put(
        url,
        json={
            "model": "claude-sonnet-5-5",
            "effort": "xhigh",
            "tools": ["get_project_state", "schedule_milestones"],
            "max_steps": 5,
            "system_prompt": "Plan in three milestones only.",
        },
        headers=auth(faculty),
    )
    assert ok.status_code == 200
    assert ok.json()["model"] == "claude-sonnet-5-5" and ok.json()["max_steps"] == 5

    # the next run uses the edited config
    fake = use_fake(turn(text("ok")))
    client.post(f"/api/projects/{project.id}/agents/planner/run", json={"task": "x"}, headers=auth(faculty))
    call = fake.messages.calls[0]
    assert call["model"] == "claude-sonnet-5-5" and call["output_config"] == {"effort": "xhigh"}
    assert call["system"][0]["text"] == "Plan in three milestones only."
    assert [t["name"] for t in call["tools"]] == ["get_project_state", "schedule_milestones"]

    assert client.post(f"{url}/reset", headers=auth(faculty)).status_code == 403
    reset = client.post(f"{url}/reset", headers=auth(admin))
    assert reset.status_code == 200 and reset.json()["effort"] == "high"
    session.expire_all()
    assert session.get(AgentConfig, "planner").model == "claude-opus-5-5"


def test_admin_tools_and_usage_stats(client, session, project, student, faculty, admin):
    assert client.get("/api/admin/tools", headers=auth(student)).status_code == 403
    tools = client.get("/api/admin/tools", headers=auth(faculty)).json()
    assert {"name", "description", "requires_approval"} <= set(tools[0])
    assert any(t["name"] == "propose_plan" and t["requires_approval"] for t in tools)

    use_fake(turn(text("hi"), usage=(1000, 100, 0, 0)))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "hi"}, headers=auth(student))
    assert client.get("/api/stats/usage", headers=auth(student)).status_code == 403
    assert client.get("/api/stats/usage", headers=auth(faculty)).status_code == 200
    stats = client.get("/api/stats/usage", headers=auth(admin)).json()
    assert stats["totals"]["runs"] == 1 and stats["totals"]["input_tokens"] == 1000
    assert stats["by_agent"][0]["agent"] == "mentor"
    assert stats["by_day"][0]["cost_usd"] == pytest.approx((1000 * 4 + 100 * 20) / 1_000_000)


def test_chat_message_rows_are_linked_to_runs(client, session, project, student):
    use_fake(turn(text("Linked.")))
    client.post(f"/api/projects/{project.id}/chat", json={"message": "q"}, headers=auth(student))
    rows = session.exec(select(ChatMessage).order_by(ChatMessage.id)).all()
    assert rows[0].run_id is None and rows[1].run_id is not None
