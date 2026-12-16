"""Server-side refusal fallbacks: beta stream for Opus/Sonnet, fallback blocks in history and the trace."""

from __future__ import annotations

import logging

import anthropic
import httpx
import pytest
from sqlmodel import select

from app.agents import llm
from app.agents.runtime import AgentRuntime
from app.agents.seed import ensure_agent_configs
from app.models import AgentConfig, AgentRun, AgentStep

from .fakes import FakeAnthropic, fallback, iteration, text, thinking, tool_use, turn


@pytest.fixture
def agents(session):
    ensure_agent_configs(session)


def runtime_with(fake):
    return AgentRuntime(client_factory=lambda: fake)


async def collect(gen):
    return [e async for e in gen]


def set_model(session, key, model):
    cfg = session.get(AgentConfig, key)
    cfg.model = model
    session.add(cfg)
    session.commit()


def bad_request(message):
    # The SDK numbers every attempt; 0 is the first (a definite rejection).
    request = httpx.Request(
        "POST", "https://api.anthropic.com/v1/messages", headers={"x-stainless-retry-count": "0"}
    )
    response = httpx.Response(400, request=request)
    return anthropic.BadRequestError(message, response=response, body={"error": {"message": message}})


@pytest.mark.parametrize(
    ("model", "path"),
    [("claude-opus-5-5", "beta"), ("claude-sonnet-5-5", "beta"), ("claude-haiku-5-5", "messages")],
)
async def test_fallbacks_are_sent_for_opus_and_sonnet_only(session, project, agents, model, path):
    set_model(session, "mentor", model)
    fake = FakeAnthropic(turn(text("Hi.")))
    await collect(runtime_with(fake).run("mentor", project_id=project.id, task="hi"))
    (call,) = fake.messages.calls
    assert fake.paths == [path]
    if path == "beta":
        assert call["betas"] == [llm.FALLBACK_BETA] == ["server-side-fallback-2026-07-01"]
        assert call["fallbacks"] == "default"
    else:
        assert "betas" not in call and "fallbacks" not in call
    assert call["model"] == model


async def test_fallback_block_is_traced_echoed_unchanged_and_not_displayed(session, project, agents):
    fake = FakeAnthropic(
        turn(
            fallback("claude-opus-5-5", "claude-opus-4-8", "cyber"),
            tool_use("get_project_state", {}),
            stop="tool_use",
            model="claude-opus-4-8",
            usage=(1000, 50, 0, 0),
            iterations=[
                iteration("claude-opus-5-5", 1000, 0),
                iteration("claude-opus-4-8", 1000, 50, kind="fallback_message"),
            ],
        ),
        turn(text("All good."), usage=(10, 5, 0, 0)),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    run_id = events[0]["data"]["run_id"]

    (fb,) = [e["data"] for e in events if e["type"] == "fallback"]
    assert (fb["from_model"], fb["to_model"], fb["category"]) == (
        "claude-opus-5-5",
        "claude-opus-4-8",
        "cyber",
    )
    steps = session.exec(
        select(AgentStep).where(AgentStep.run_id == run_id, AgentStep.type == "fallback")
    ).all()
    assert [s.payload["to_model"] for s in steps] == ["claude-opus-4-8"]

    echoed = fake.messages.calls[1]["messages"][1]
    assert echoed["role"] == "assistant"
    assert echoed["content"][0] == fallback("claude-opus-5-5", "claude-opus-4-8", "cyber")
    assert echoed["content"][1]["type"] == "tool_use"

    finished = events[-1]["data"]
    assert finished["status"] == "done" and finished["final_text"] == "All good."
    assert all("fallback" not in e["data"].get("delta", "") for e in events if e["type"] == "text")

    # Each attempt is costed at its own model's price; the second turn on the requested model.
    run = session.get(AgentRun, run_id)
    expected = (1000 * 4.0 + 1000 * 5.0 + 50 * 25.0 + 10 * 4.0 + 5 * 20.0) / 1_000_000
    assert run.cost_usd == pytest.approx(expected)
    assert (run.input_tokens, run.output_tokens) == (2010, 55)


async def test_mid_output_fallback_drops_declined_thinking_and_tool_calls(session, project, agents):
    declined = tool_use("get_project_state", {}, id="toolu_declined")
    served = tool_use("get_project_state", {}, id="toolu_served")
    fake = FakeAnthropic(
        turn(
            thinking("declined reasoning"),
            text("Partial "),
            declined,
            fallback(),
            text("answer."),
            served,
            stop="tool_use",
            model="claude-opus-4-8",
        ),
        turn(text("Done.")),
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    calls = [e["data"] for e in events if e["type"] == "tool_call"]
    assert len(calls) == 1  # the declined model's tool call never runs
    echoed = fake.messages.calls[1]["messages"][1]["content"]
    assert [b["type"] for b in echoed] == ["text", "fallback", "text", "tool_use"]
    assert echoed[3]["id"] == "toolu_served"
    results = fake.messages.calls[1]["messages"][2]["content"]
    assert [r["tool_use_id"] for r in results] == ["toolu_served"]
    assert events[-1]["data"]["status"] == "done"


async def test_sticky_fallback_turn_is_recorded(session, project, agents):
    fake = FakeAnthropic(
        turn(
            text("Served by the fallback model."),
            model="claude-opus-4-8",
            iterations=[iteration("claude-opus-4-8", 100, 20, kind="fallback_message")],
        )
    )
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    (fb,) = [e["data"] for e in events if e["type"] == "fallback"]
    assert fb["from_model"] == "claude-opus-5-5" and fb["to_model"] == "claude-opus-4-8"
    assert fb["sticky"] is True


async def test_rejected_fallbacks_param_is_retried_once_without_it(session, project, agents, caplog):
    fake = FakeAnthropic(
        bad_request("fallbacks: Extra inputs are not permitted"),
        turn(text("Plain answer.")),
    )
    with caplog.at_level(logging.WARNING):
        events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    assert events[-1]["data"]["status"] == "done"
    assert fake.paths == ["beta", "messages"]
    assert "fallbacks" in fake.messages.calls[0]
    assert "fallbacks" not in fake.messages.calls[1] and "betas" not in fake.messages.calls[1]
    assert any("fallback" in r.getMessage().lower() for r in caplog.records if r.levelno == logging.WARNING)


async def test_other_bad_requests_are_not_retried(session, project, agents):
    fake = FakeAnthropic(bad_request("max_tokens: too large"))
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    assert events[-1]["data"]["status"] == "failed"
    assert fake.paths == ["beta"]


async def test_checkin_nudge_uses_fallbacks(session, project):
    from app.services.checkin import run_checkin

    async def no_commits(url, since):
        return 0

    ensure_agent_configs(session)
    fake = FakeAnthropic(turn(text("Keep going.")))
    llm.set_client_factory(lambda: fake)
    nudge = await run_checkin(session, project, commit_counter=no_commits)
    assert nudge.data["source"] == "llm"
    assert fake.paths == ["beta"]
    assert fake.messages.calls[0]["fallbacks"] == "default"


async def test_trace_replay_includes_fallback_steps(session, project, agents):
    from app.api.agents_routes import replay_events

    fake = FakeAnthropic(turn(fallback(), text("Hi."), model="claude-opus-4-8"))
    events = await collect(runtime_with(fake).run("mentor", project_id=project.id, task="x"))
    run = session.get(AgentRun, events[0]["data"]["run_id"])
    steps = session.exec(select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.idx)).all()
    replayed = [e for e in replay_events(run, list(steps)) if e["type"] == "fallback"]
    assert [e["data"]["to_model"] for e in replayed] == ["claude-opus-4-8"]
