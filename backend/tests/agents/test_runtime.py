import anthropic
import httpx
import pytest
from sqlmodel import select

from app.agents import llm
from app.agents.runtime import AgentRuntime, normalise_history
from app.agents.seed import ensure_agent_configs
from app.models import AgentConfig, AgentRun, AgentStep, Proposal, Review

from .fakes import FakeAnthropic, text, thinking, tool_use, turn

SCOPE_ARGS = {
    "title": "Scope v1",
    "problem_statement": "Shoppers cannot tell which reviews are useful.",
    "objectives": ["Macro-F1 >= 0.85 by week 8"],
    "in_scope": ["English reviews"],
    "out_of_scope": ["Sarcasm"],
    "deliverables": ["Model"],
    "success_metrics": ["Macro-F1 >= 0.85"],
    "risks": [{"risk": "Noise", "likelihood": "low", "impact": "high", "mitigation": "Audit"}],
    "feasibility_score": 80,
    "feasibility_notes": "OK",
}


@pytest.fixture
def agents(session):
    ensure_agent_configs(session)


def runtime_with(fake):
    return AgentRuntime(client_factory=lambda: fake)


async def collect(gen):
    return [e async for e in gen]


def types(events):
    return [e["type"] for e in events]


def steps(session, run_id):
    return session.exec(select(AgentStep).where(AgentStep.run_id == run_id).order_by(AgentStep.idx)).all()


async def test_plain_answer_streams_and_persists(session, project, agents):
    fake = FakeAnthropic(turn(thinking("The team asks about scope."), text("Start with a narrow problem.")))
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="Where do we start?"))

    assert types(events)[0] == "run_started" and types(events)[-1] == "run_finished"
    assert set(types(events)) == {"run_started", "thinking", "text", "usage", "run_finished"}
    assert types(events).index("thinking") < types(events).index("text") < types(events).index("usage")
    assert (
        "".join(e["data"]["delta"] for e in events if e["type"] == "text") == "Start with a narrow problem."
    )
    assert (
        "".join(e["data"]["text"] for e in events if e["type"] == "thinking") == "The team asks about scope."
    )
    finished = events[-1]["data"]
    assert finished["status"] == "done" and finished["final_text"] == "Start with a narrow problem."
    assert all(e["data"]["agent"] == "mentor" and e["data"]["run_id"] == finished["run_id"] for e in events)

    run = session.get(AgentRun, finished["run_id"])
    assert run.status == "done" and run.finished_at is not None and run.trigger == "api"
    assert [s.type for s in steps(session, run.id)] == ["thinking", "text"]

    (call,) = fake.messages.calls
    assert call["model"] == "claude-opus-5-5" and call["max_tokens"] == 16000
    assert call["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert call["output_config"] == {"effort": "medium"}
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    # Top-level automatic caching moves a breakpoint to the end of the conversation on every turn, so a
    # tool loop reads its growing history from the cache instead of paying full input price for it again.
    assert call["cache_control"] == {"type": "ephemeral"}
    assert "temperature" not in call and "tool_choice" not in call
    assert [t["name"] for t in call["tools"]] == ["delegate", "get_project_state"]
    assert all(t["strict"] is True for t in call["tools"])
    (message,) = call["messages"]
    assert message["role"] == "user"
    assert message["content"].startswith("<project_context>") and message["content"].endswith(
        "Where do we start?"
    )


async def test_two_tools_in_one_turn_return_one_user_message(session, project, agents):
    cfg = session.get(AgentConfig, "planner")
    fake = FakeAnthropic(
        turn(
            thinking("Need state and checklist."),
            text("Let me look."),
            tool_use("get_project_state", {}, id="toolu_a"),
            tool_use("get_checklist", {}, id="toolu_b"),
            stop="tool_use",
        ),
        turn(text("Here is the plan outline.")),
    )
    events = await collect(runtime_with(fake).run(cfg.key, project_id=project.id, task="Plan it"))
    assert types(events).count("tool_call") == 2 and types(events).count("tool_result") == 2
    results = [e["data"] for e in events if e["type"] == "tool_result"]
    calls = [e["data"] for e in events if e["type"] == "tool_call"]
    assert [r["step_id"] for r in results] == [c["step_id"] for c in calls]
    assert all(r["ok"] for r in results)

    second = fake.messages.calls[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assistant = second[1]["content"]
    assert [b["type"] for b in assistant] == ["thinking", "text", "tool_use", "tool_use"]
    assert assistant[0]["signature"].startswith("sig-")  # thinking block passed back unchanged
    tool_results = second[2]["content"]
    assert [r["tool_use_id"] for r in tool_results] == ["toolu_a", "toolu_b"]
    assert all(r["type"] == "tool_result" and "is_error" not in r for r in tool_results)
    assert events[-1]["data"]["status"] == "done"


async def test_tool_errors_become_is_error_results(session, project, agents, monkeypatch):
    from app.agents.tools import project as project_tools

    def boom(*a, **k):
        raise RuntimeError("db exploded")

    # the get_project_state handler crashes; the runtime's own context building is unaffected
    monkeypatch.setattr(project_tools, "project_state", boom)
    fake = FakeAnthropic(
        turn(
            tool_use("verify_url", {"url": "https://example.org"}, id="t1"),  # not a mentor tool
            tool_use("get_project_state", {"unexpected": 1}, id="t2"),  # invalid input
            tool_use("delegate", {"agent": "nobody", "task": "x"}, id="t3"),  # enum violation
            tool_use("get_project_state", {}, id="t4"),  # handler crash
            stop="tool_use",
        ),
        turn(text("Sorry, I could not read the project.")),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="hi"))
    results = [e["data"] for e in events if e["type"] == "tool_result"]
    assert [r["ok"] for r in results] == [False, False, False, False]
    assert "not available to the Mentor agent" in results[0]["summary"]
    assert "input.unexpected is not allowed" in results[1]["summary"]
    assert "must be one of" in results[2]["summary"]
    assert "failed unexpectedly (RuntimeError)" in results[3]["summary"]
    assert results[3]["output"] == {"error": results[3]["summary"]}

    tool_msg = fake.messages.calls[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in tool_msg] == ["t1", "t2", "t3", "t4"]
    assert all(r["is_error"] is True for r in tool_msg)
    assert events[-1]["data"]["status"] == "done"


async def test_refusal_stops_with_status_refused(session, project, agents):
    fake = FakeAnthropic(
        turn(
            stop="refusal",
            stop_details={"type": "refusal", "category": "cyber", "explanation": "Not allowed"},
        )
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="..."))
    finished = events[-1]["data"]
    assert finished["status"] == "refused"
    assert "declined" in finished["error"] and "cyber" in finished["error"]
    run = session.get(AgentRun, finished["run_id"])
    assert run.status == "refused"
    assert [s.type for s in steps(session, run.id)] == ["error"]


async def test_step_limit_does_not_run_the_last_tool_call(session, project, agents):
    cfg = session.get(AgentConfig, "mentor")
    cfg.max_steps = 2
    session.add(cfg)
    session.commit()
    fake = FakeAnthropic(
        turn(tool_use("get_project_state", {}), stop="tool_use"),
        turn(tool_use("get_project_state", {}), stop="tool_use"),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="loop"))
    assert types(events).count("tool_call") == 1
    assert events[-1]["data"]["status"] == "step_limit"
    assert len(fake.messages.calls) == 2


async def test_pause_turn_continues_and_max_tokens_with_pending_tool_fails(session, project, agents):
    fake = FakeAnthropic(
        turn(text("Working..."), stop="pause_turn"),
        turn(tool_use("get_project_state", {}), stop="max_tokens"),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    assert "tool_call" not in types(events)
    assert "error" in types(events)
    finished = events[-1]["data"]
    assert finished["status"] == "failed" and "max_tokens" in finished["error"]
    second = fake.messages.calls[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant"]  # pause_turn: resend with the partial turn


async def test_usage_and_cost_accumulate_across_turns(session, project, agents):
    fake = FakeAnthropic(
        turn(tool_use("get_project_state", {}), stop="tool_use", usage=(1000, 200, 3000, 4000)),
        turn(text("done"), usage=(500, 100, 7000, 0)),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    usages = [e["data"] for e in events if e["type"] == "usage"]
    assert len(usages) == 2
    assert usages[0]["input_tokens"] == 1000 and usages[1]["input_tokens"] == 1500
    run = session.get(AgentRun, events[-1]["data"]["run_id"])
    assert (run.input_tokens, run.output_tokens, run.cache_read_tokens, run.cache_write_tokens) == (
        1500,
        300,
        10000,
        4000,
    )
    expected = (1500 * 4 + 300 * 20 + 10000 * 0.2 + 4000 * 5) / 1_000_000
    assert run.cost_usd == pytest.approx(expected)
    assert usages[-1]["cost_usd"] == pytest.approx(expected)


async def test_missing_api_key_fails_fast(session, project, agents, monkeypatch):
    llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", None)
    events = await collect(AgentRuntime().run("mentor", project_id=project.id, task="hello"))
    assert types(events) == ["run_started", "error", "run_finished"]
    assert events[1]["data"]["message"].startswith("No API key is saved for your account")
    run = session.get(AgentRun, events[0]["data"]["run_id"])
    assert run.status == "failed" and "No API key" in run.error


async def test_api_errors_are_reported(session, project, agents):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    err = anthropic.RateLimitError("slow down", response=httpx.Response(429, request=req), body=None)
    events = await collect(runtime_with(FakeAnthropic(err)).run("mentor", project_id=project.id, task="x"))
    assert types(events) == ["run_started", "error", "run_finished"]
    assert "rate limiting" in events[1]["data"]["message"]
    assert events[-1]["data"]["status"] == "failed"


async def test_unknown_or_disabled_agent(session, project, agents):
    events = await collect(runtime_with(FakeAnthropic()).run("ghost", project_id=project.id, task="x"))
    assert events[1]["data"]["message"] == "Unknown agent 'ghost'."
    cfg = session.get(AgentConfig, "scope")
    cfg.enabled = False
    session.add(cfg)
    session.commit()
    events = await collect(runtime_with(FakeAnthropic()).run("scope", project_id=project.id, task="x"))
    assert "disabled" in events[1]["data"]["message"]


async def test_delegation_runs_child_and_forwards_events(session, project, agents):
    fake = FakeAnthropic(
        turn(
            text("Let me get the scope specialist."),
            tool_use(
                "delegate", {"agent": "scope", "task": "Refine the idea into a SMART scope."}, id="del1"
            ),
            stop="tool_use",
        ),
        turn(thinking("Draft scope."), tool_use("propose_scope", SCOPE_ARGS, id="ps1"), stop="tool_use"),
        turn(text("Proposed Scope v1 for approval.")),
        turn(text("The scope specialist drafted a proposal; review it on the project page.")),
    )
    events = await collect(
        runtime_with(fake).run("mentor", project_id=project.id, task="Help us scope", trigger="chat")
    )
    seq = [(e["type"], e["data"]["agent"]) for e in events]
    parent_id = events[0]["data"]["run_id"]
    i_delegate = seq.index(("delegate", "mentor"))
    assert seq[i_delegate + 1] == ("run_started", "scope")
    assert ("proposal", "scope") in seq
    assert ("run_finished", "scope") in seq
    assert seq[-1] == ("run_finished", "mentor")

    delegate = events[i_delegate]["data"]
    child_id = delegate["child_run_id"]
    assert delegate["to_agent"] == "scope" and delegate["task"].startswith("Refine")
    child = session.get(AgentRun, child_id)
    assert child.parent_run_id == parent_id and child.trigger == "delegate" and child.status == "done"
    assert events[i_delegate + 1]["data"]["parent_run_id"] == parent_id

    proposal = session.exec(select(Proposal)).one()
    assert proposal.run_id == child_id and proposal.status == "draft"
    proposal_event = next(e for e in events if e["type"] == "proposal")["data"]
    assert proposal_event["proposal_id"] == proposal.id and proposal_event["kind"] == "scope"

    delegate_result = next(
        e for e in events if e["type"] == "tool_result" and e["data"]["tool"] == "delegate"
    )
    assert delegate_result["data"]["ok"] is True
    assert delegate_result["data"]["output"]["final_text"] == "Proposed Scope v1 for approval."
    mentor_followup = fake.messages.calls[3]["messages"][-1]["content"][0]
    assert mentor_followup["tool_use_id"] == "del1"
    assert "Proposed Scope v1 for approval." in mentor_followup["content"]
    child_request = fake.messages.calls[1]
    assert child_request["output_config"] == {"effort": "high"}
    assert child_request["messages"][0]["content"].endswith("Refine the idea into a SMART scope.")
    assert events[-1]["data"]["status"] == "done"
    assert [s.type for s in steps(session, parent_id)].count("delegate") == 1


async def test_delegation_guards_loops_and_depth(session, project, agents):
    scope = session.get(AgentConfig, "scope")
    scope.tools = [*scope.tools, "delegate"]
    session.add(scope)
    session.commit()
    fake = FakeAnthropic(
        turn(tool_use("delegate", {"agent": "scope", "task": "scope it"}), stop="tool_use"),  # mentor
        turn(
            tool_use("delegate", {"agent": "scope", "task": "again"}), stop="tool_use"
        ),  # scope -> scope: loop
        turn(text("I will do it myself.")),  # scope
        turn(text("Done.")),  # mentor
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    loop_result = [e["data"] for e in events if e["type"] == "tool_result" and e["data"]["agent"] == "scope"][
        0
    ]
    assert (
        loop_result["ok"] is False
        and "Delegation loop refused: mentor -> scope -> scope" in loop_result["summary"]
    )

    # at the maximum depth the delegate tool is not even offered
    fake2 = FakeAnthropic(turn(text("ok")))
    await collect(runtime_with(fake2).run("mentor", project_id=project.id, task="x", depth=2))
    assert [t["name"] for t in fake2.messages.calls[0]["tools"]] == ["get_project_state"]


async def test_delegated_reviewer_creates_and_closes_review(session, project, submission, agents):
    fake = FakeAnthropic(
        turn(tool_use("delegate", {"agent": "reviewer", "task": "Review the proposal"}), stop="tool_use"),
        turn(text("I could not finish.")),  # reviewer ends without finalize_review
        turn(text("The review did not complete.")),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="review please"))
    review = session.exec(select(Review)).one()
    child_id = next(e for e in events if e["type"] == "delegate")["data"]["child_run_id"]
    assert review.run_id == child_id and review.submission_id == submission.id
    assert review.status == "failed"
    reviewer_request = fake.messages.calls[1]["messages"][0]["content"]
    assert "<review_context>" in reviewer_request and f'"id": {submission.id}' in reviewer_request


async def test_delegated_reviewer_without_submission(session, project, agents):
    fake = FakeAnthropic(
        turn(tool_use("delegate", {"agent": "reviewer", "task": "Review"}), stop="tool_use"),
        turn(text("Please upload a submission first.")),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    result = next(e["data"] for e in events if e["type"] == "tool_result")
    assert result["ok"] is False and "no submission" in result["summary"]


async def test_cancelled_run_is_recorded(session, project, agents):
    fake = FakeAnthropic(turn(text("A long answer that the client never reads to the end.")))
    gen = runtime_with(fake).run("mentor", project_id=project.id, task="x")
    first = await gen.__anext__()
    await gen.__anext__()
    await gen.aclose()
    session.expire_all()
    run = session.get(AgentRun, first["data"]["run_id"])
    assert run.status == "failed" and run.error.startswith("Cancelled")


def test_normalise_history():
    history = [
        {"role": "assistant", "content": "Welcome!"},
        {"role": "user", "content": "a"},
        {"role": "user", "content": "b"},
        {"role": "assistant", "content": ""},
        {"role": "assistant", "content": "c"},
        {"role": "system", "content": "ignored"},
    ]
    assert normalise_history(history) == [
        {"role": "user", "content": "a\n\nb"},
        {"role": "assistant", "content": "c"},
    ]


async def test_history_is_sent_before_the_new_message(session, project, agents):
    fake = FakeAnthropic(turn(text("ok")))
    history = [{"role": "user", "content": "earlier q"}, {"role": "assistant", "content": "earlier a"}]
    await collect(runtime_with(fake).run("mentor", project_id=project.id, task="new q", history=history))
    sent = fake.messages.calls[0]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"] == "earlier q" and sent[2]["content"].endswith("new q")


async def test_cancelling_during_a_delegation_closes_the_child_and_its_review(
    session, project, submission, agents
):
    fake = FakeAnthropic(
        turn(tool_use("delegate", {"agent": "reviewer", "task": "Review it"}), stop="tool_use"),
        turn(text("Reading the submission carefully before judging anything at all.")),
    )
    gen = runtime_with(fake).run("mentor", project_id=project.id, task="review")
    seen = []
    async for event in gen:
        seen.append(event)
        if event["type"] == "text" and event["data"]["agent"] == "reviewer":
            break  # the client goes away mid-way through the child's answer
    await gen.aclose()
    session.expire_all()
    runs = session.exec(select(AgentRun).order_by(AgentRun.id)).all()
    assert [(r.agent, r.status) for r in runs] == [("mentor", "failed"), ("reviewer", "failed")]
    assert all(r.error.startswith("Cancelled") for r in runs)
    assert session.exec(select(Review)).one().status == "failed"


async def test_a_database_error_still_finishes_the_run(session, project, agents, monkeypatch):
    from sqlalchemy import text as sql

    from app.agents import runtime as runtime_mod

    original = runtime_mod._RunState.step

    def broken_step(self, step_type, payload, **kw):
        if step_type == "text":
            self.db.execute(sql("SELECT * FROM table_that_does_not_exist"))
        return original(self, step_type, payload, **kw)

    monkeypatch.setattr(runtime_mod._RunState, "step", broken_step)
    events = await collect(
        runtime_with(FakeAnthropic(turn(text("hi")))).run("mentor", project_id=project.id, task="x")
    )
    assert types(events)[-2:] == ["error", "run_finished"]
    assert "Internal error" in events[-2]["data"]["message"]
    session.expire_all()
    assert session.get(AgentRun, events[0]["data"]["run_id"]).status == "failed"


async def test_max_tokens_after_a_tool_round_ends_cleanly(session, project, agents):
    # With the 16k output cap, a long final answer after tool calls can be cut off: the run ends "done" with
    # the partial answer and a clear error, the tool ran exactly once, and both calls are settled.
    from app.models import ModelCallLedger

    fake = FakeAnthropic(
        turn(tool_use("get_project_state", {}), stop="tool_use"),
        turn(text("Here is the long plan, part one"), stop="max_tokens"),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    assert types(events).count("tool_call") == 1 and len(fake.messages.calls) == 2
    error = next(e for e in events if e["type"] == "error")["data"]["message"]
    assert "max_tokens" in error
    finished = events[-1]["data"]
    assert finished["status"] == "done" and finished["final_text"] == "Here is the long plan, part one"
    calls = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert [c.status for c in calls] == ["settled", "settled"]


async def test_truncated_answer_is_flagged(session, project, agents):
    fake = FakeAnthropic(turn(text("A long answer that stops mid"), stop="max_tokens"))
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    assert (
        "error" in types(events)
        and "cut off" in next(e for e in events if e["type"] == "error")["data"]["message"]
    )
    assert events[-1]["data"]["status"] == "done" and events[-1]["data"]["final_text"].startswith(
        "A long answer"
    )
