"""Bring your own key: encrypted key storage, the OpenAI and Gemini clients, and demo mode (recorded runs)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.agents import llm
from app.agents.pricing import TokenUsage, cost_usd
from app.agents.providers import ProviderAPIError, public_catalog
from app.agents.providers.gemini_client import GeminiClient
from app.agents.providers.openai_client import OpenAIClient, to_openai_messages
from app.agents.runtime import AgentRuntime
from app.agents.seed import ensure_agent_configs
from app.demo import recorded
from app.main import app
from app.models import AgentRun, ChatMessage, Review, UserApiKey
from app.services import user_keys

from .conftest import auth, make_user

SECRET = "test-secret-" + "x" * 40
KEY = "sk-test-0123456789abcdefWXYZ"


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setattr(llm.get_settings(), "key_encryption_secret", SECRET)


@pytest.fixture
def agents(session):
    ensure_agent_configs(session)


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


@pytest.fixture
def accept_keys(monkeypatch):
    """The provider's free validation call, answered here: keys containing "bad" are rejected."""
    calls = []

    async def validate(provider, api_key, model):
        calls.append((provider, model))
        if "bad" in api_key:
            raise ProviderAPIError(provider, "rejected the API key", 401, True)

    monkeypatch.setattr(llm, "validate_key", validate)
    return calls


# ---------------------------------------------------------------- key storage


def test_key_is_encrypted_at_rest_and_never_returned(client, session, student, secret, accept_keys):
    res = client.put(
        "/api/account/ai-key",
        json={"provider": "openai", "api_key": KEY, "model": "gpt-6-luna"},
        headers=auth(student),
    )
    assert res.status_code == 200, res.text
    assert KEY not in res.text
    assert res.json()["key"] == {
        **res.json()["key"],
        "provider": "openai",
        "model": "gpt-6-luna",
        "last4": "WXYZ",
    }
    assert accept_keys == [("openai", "gpt-6-luna")]
    row = session.exec(select(UserApiKey).where(UserApiKey.user_id == student.id)).one()
    assert KEY not in row.ciphertext and row.ciphertext
    assert user_keys.load(session, student.id).api_key == KEY
    got = client.get("/api/account/ai-key", headers=auth(student))
    assert KEY not in got.text and got.json()["key"]["last4"] == "WXYZ"
    export = client.get("/api/account/export", headers=auth(student))
    assert KEY not in export.text and row.ciphertext not in export.text
    assert export.json()["ai_key"]["provider"] == "openai"


def test_rejected_or_malformed_keys_are_not_saved_or_echoed(client, session, student, secret, accept_keys):
    bad = "sk-bad-0123456789abcdef"
    res = client.put(
        "/api/account/ai-key", json={"provider": "openai", "api_key": bad}, headers=auth(student)
    )
    assert res.status_code == 400 and bad not in res.text
    res = client.put("/api/account/ai-key", json={"provider": "acme", "api_key": KEY}, headers=auth(student))
    assert res.status_code == 422 and KEY not in res.text
    res = client.put(
        "/api/account/ai-key",
        json={"provider": "gemini", "api_key": KEY, "model": "gpt-6-luna"},
        headers=auth(student),
    )
    assert res.status_code == 422 and KEY not in res.text
    res = client.put(
        "/api/account/ai-key", json={"provider": "openai", "api_key": "short"}, headers=auth(student)
    )
    assert res.status_code == 422
    for odd in ("sk-with space-0123456789", "sk-\u00e9-0123456789abc", "sk-tab\t0123456789abc"):
        res = client.put(
            "/api/account/ai-key", json={"provider": "openai", "api_key": odd}, headers=auth(student)
        )
        assert res.status_code == 422 and odd not in res.text
    # Malformed bodies: FastAPI would echo the body in a 422; this route never does.
    for body in (
        {"api_key": KEY},
        {"provider": "openai", "api_key": KEY, "extra": 1},
        [KEY],
        {"provider": 1, "api_key": KEY},
    ):
        res = client.put("/api/account/ai-key", json=body, headers=auth(student))
        assert res.status_code == 422 and KEY not in res.text, res.text
    assert session.exec(select(UserApiKey)).all() == []


async def test_a_caller_reading_only_the_final_message_still_gets_text_and_usage():
    """The check-in calls get_final_message() without iterating: the adapters read the stream themselves."""
    sdk = FakeOpenAISDK([_chunk(content="Keep going."), _chunk(finish="stop"), _chunk(usage=_usage(300, 12))])
    client = OpenAIClient("sk-test", "gpt-6-luna", sdk=sdk)
    async with llm.message_stream(
        client, {"model": "gpt-6-luna", "max_tokens": 50, "messages": []}
    ) as stream:
        message = await stream.get_final_message()
    assert message.content[0].text == "Keep going." and message.usage.input_tokens == 300
    gemini = GeminiClient(
        "k",
        "gemini-4-hydrogen",
        sdk=FakeGeminiSDK(
            [
                _gchunk(
                    [SimpleNamespace(text="Fine.", thought=False, function_call=None)],
                    finish="STOP",
                    usage=_gusage(80, 5),
                )
            ]
        ),
    )
    async with llm.message_stream(
        gemini, {"model": "gemini-4-hydrogen", "max_tokens": 50, "messages": []}
    ) as stream:
        message = await stream.get_final_message()
    assert message.content[0].text == "Fine." and message.usage.output_tokens == 5


def test_without_a_secret_key_storage_is_off(client, student, accept_keys, monkeypatch):
    monkeypatch.setattr(llm.get_settings(), "key_encryption_secret", None)
    res = client.put(
        "/api/account/ai-key", json={"provider": "openai", "api_key": KEY}, headers=auth(student)
    )
    assert res.status_code == 503
    assert client.get("/api/account/ai-key", headers=auth(student)).json() == {
        "storage_configured": False,
        "key": None,
    }


def test_key_can_change_model_and_be_deleted(client, session, student, secret, accept_keys):
    client.put("/api/account/ai-key", json={"provider": "gemini", "api_key": KEY}, headers=auth(student))
    assert user_keys.load(session, student.id).model == "gemini-4-hydrogen"  # the provider's default
    res = client.patch("/api/account/ai-key", json={"model": "gemini-3.5-flash-lite"}, headers=auth(student))
    assert res.json()["key"]["model"] == "gemini-3.5-flash-lite"
    assert (
        client.patch("/api/account/ai-key", json={"model": "gpt-6-luna"}, headers=auth(student)).status_code
        == 422
    )
    assert client.delete("/api/account/ai-key", headers=auth(student)).status_code == 204
    session.expire_all()
    assert user_keys.load(session, student.id) is None


def test_another_secret_cannot_open_a_saved_key(session, student, secret, monkeypatch):
    user_keys.save(session, student.id, "anthropic", "claude-sonnet-5-5", KEY)
    monkeypatch.setattr(llm.get_settings(), "key_encryption_secret", "another-secret-" + "y" * 40)
    assert user_keys.load(session, student.id) is None


def test_deleting_the_account_deletes_the_key(client, session, student, secret, accept_keys):
    client.put("/api/account/ai-key", json={"provider": "openai", "api_key": KEY}, headers=auth(student))
    res = client.request(
        "DELETE",
        "/api/account",
        json={"password": "pw123456"},
        headers=auth(student),
    )
    assert res.status_code == 204, res.text
    assert session.exec(select(UserApiKey)).all() == []


def test_catalog_lists_three_providers_with_prices_and_steps(client, student):
    catalog = client.get("/api/account/ai-providers", headers=auth(student)).json()
    assert [p["id"] for p in catalog] == ["anthropic", "openai", "gemini"]
    for provider in catalog:
        assert provider["steps"] and provider["key_url"].startswith("https://")
        assert provider["default_model"] in [m["id"] for m in provider["models"]]
        assert all(m["input_per_mtok"] > 0 and m["output_per_mtok"] > 0 for m in provider["models"])
    assert public_catalog() == catalog


def test_spend_uses_the_picked_models_price():
    usage = TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000, cache_read_input_tokens=1_000_000)
    assert cost_usd("gpt-6.1-terra", usage) == pytest.approx(1.00 + 5.00 + 0.05)
    assert cost_usd("gemini-4-hydrogen", usage) == pytest.approx(1.50 + 7.50 + 0.075)


# ---------------------------------------------------------------- no owner key, ever


async def test_a_run_never_falls_back_to_the_server_key(session, project, agents, monkeypatch):
    llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", "sk-ant-owner-key-should-never-be-used")
    built = []
    monkeypatch.setattr(llm, "_build_client", lambda key, **o: built.append(key))
    events = [e async for e in AgentRuntime().run("mentor", project_id=project.id, task="hi", user_id=None)]
    assert [e["type"] for e in events] == ["run_started", "error", "run_finished"]
    assert events[1]["data"]["message"].startswith("No API key is saved")
    assert built == []  # no client was ever built on the owner's key


# ---------------------------------------------------------------- demo mode


def test_chat_without_a_key_replays_a_recorded_run_and_writes_nothing(client, session, project, student):
    llm.set_client_factory(None)
    monkeypatch_pace = recorded.TEXT_DELAY_S, recorded.STEP_DELAY_S
    recorded.TEXT_DELAY_S = recorded.STEP_DELAY_S = 0
    try:
        res = client.post(
            f"/api/projects/{project.id}/chat",
            json={"message": "What should we do first this week?"},
            headers=auth(student),
        )
    finally:
        recorded.TEXT_DELAY_S, recorded.STEP_DELAY_S = monkeypatch_pace
    events = parse_sse(res.text)
    name, banner = events[0]
    assert name == "recorded" and banner["label"] == "Recorded run"
    assert banner["question"].startswith("What should we do first")  # the closest recorded question
    assert banner["model"] == "claude-opus-5-5" and banner["original_cost_usd"] > 0
    finished = [d for n, d in events if n == "run_finished"]
    assert finished[-1]["status"] == "done" and finished[-1]["final_text"]
    assert all(d["run_id"] < 0 for n, d in events if n in ("run_started", "run_finished"))
    assert all(d["cost_usd"] == 0 for n, d in events if n == "usage")
    assert session.exec(select(AgentRun)).all() == []
    assert session.exec(select(ChatMessage)).all() == []


def test_recorded_mentor_run_includes_its_delegated_scope_run(client, project, student):
    llm.set_client_factory(None)
    res = client.post(
        f"/api/projects/{project.id}/chat",
        json={"message": "Please refine our idea into a scope for the X-ray project"},
        headers=auth(student),
    )
    events = parse_sse(res.text)
    started = [d for n, d in events if n == "run_started"]
    assert [d["agent"] for d in started] == ["mentor", "scope"]
    assert started[1]["parent_run_id"] == started[0]["run_id"]
    assert not [n for n, _ in events if n == "proposal"]  # the sample project's proposals are not offered
    calls = {d["step_id"] for n, d in events if n == "tool_call"}
    assert all(d["step_id"] in calls for n, d in events if n == "tool_result")


def test_specialists_and_review_replay_without_a_key(client, session, project, student, submission):
    llm.set_client_factory(None)
    for agent in ("scope", "datasets", "planner"):
        res = client.post(
            f"/api/projects/{project.id}/agents/{agent}/run", json={"task": "go"}, headers=auth(student)
        )
        events = parse_sse(res.text)
        assert events[0][0] == "recorded" and events[0][1]["agent"] == agent
    res = client.post(
        f"/api/projects/{project.id}/submissions/{submission.id}/review", json={}, headers=auth(student)
    )
    events = parse_sse(res.text)
    assert events[0][1]["agent"] == "reviewer"
    assert session.exec(select(Review)).all() == []
    assert session.exec(select(AgentRun)).all() == []


def test_recordings_hold_only_real_runs_and_no_secrets():
    data = recorded.recordings()
    text = json.dumps(data)
    assert "sk-ant" not in text and "@uni.test" not in text
    assert all(r["cost_usd"] > 0 and r["model"].startswith("claude-") for r in data["runs"].values())
    for run_id in (*recorded.CHAT_RUNS, *recorded.AGENT_RUNS.values()):
        assert str(run_id) in data["runs"]


# ---------------------------------------------------------------- OpenAI client


def _chunk(content=None, tool_calls=None, finish=None, usage=None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    choices = [] if usage is not None else [SimpleNamespace(delta=delta, finish_reason=finish)]
    return SimpleNamespace(choices=choices, usage=usage, model="gpt-6.1-terra-2026-11-01")


def _call(index, id=None, name=None, arguments=None):
    return SimpleNamespace(index=index, id=id, function=SimpleNamespace(name=name, arguments=arguments))


class _AsyncList:
    def __init__(self, items):
        self._items = list(items)

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for item in self._items:
            yield item


class FakeOpenAISDK:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        return _AsyncList(self.responses.pop(0))


def _usage(prompt, completion, cached=0):
    return SimpleNamespace(
        prompt_tokens=prompt,
        completion_tokens=completion,
        prompt_tokens_details=SimpleNamespace(cached_tokens=cached),
    )


async def test_runtime_runs_a_tool_loop_on_openai(session, project, agents):
    sdk = FakeOpenAISDK(
        [
            _chunk(content="Let me look. "),
            _chunk(tool_calls=[_call(0, id="call_1", name="get_project_state", arguments="{")]),
            _chunk(tool_calls=[_call(0, arguments="}")], finish="tool_calls"),
            _chunk(usage=_usage(1000, 50, cached=200)),
        ],
        [_chunk(content="All on track."), _chunk(finish="stop"), _chunk(usage=_usage(1500, 30, cached=1000))],
    )
    client = OpenAIClient("sk-test", "gpt-6.1-terra", sdk=sdk)
    client.own_key = True
    events = [
        e
        async for e in AgentRuntime(client_factory=lambda: client).run(
            "mentor", project_id=project.id, task="Status?"
        )
    ]
    kinds = [e["type"] for e in events]
    assert "tool_call" in kinds and "tool_result" in kinds and kinds[-1] == "run_finished"
    result = next(e["data"] for e in events if e["type"] == "tool_result")
    assert result["ok"] is True and result["tool"] == "get_project_state"
    run = session.get(AgentRun, events[0]["data"]["run_id"])
    assert run.model == "gpt-6.1-terra" and run.status == "done" and run.final_text == "All on track."
    assert run.input_tokens == 800 + 500 and run.cache_read_tokens == 200 + 1000
    expected = ((800 + 500) * 1.00 + (50 + 30) * 5.00 + (200 + 1000) * 0.05) / 1_000_000
    assert run.cost_usd == pytest.approx(expected)
    first, second = sdk.requests
    assert first["model"] == "gpt-6.1-terra" and first["messages"][0]["role"] == "system"
    assert first["tools"][0]["type"] == "function" and "thinking" not in first
    assistant = next(m for m in second["messages"] if m["role"] == "assistant")
    assert assistant["tool_calls"][0]["id"] == "call_1"
    tool = next(m for m in second["messages"] if m["role"] == "tool")
    assert tool["tool_call_id"] == "call_1" and "today" in tool["content"]


def test_openai_message_conversion_keeps_errors_and_order():
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "t", "input": {"x": 1}}]},
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "a", "content": "boom", "is_error": True}],
        },
    ]
    out = to_openai_messages([{"type": "text", "text": "sys"}], messages)
    assert [m["role"] for m in out] == ["system", "user", "assistant", "tool"]
    assert out[2]["tool_calls"][0]["function"]["arguments"] == '{"x": 1}'
    assert out[3]["content"] == "Error: boom"


async def test_openai_errors_become_user_safe_and_unbilled_before_streaming():
    import httpx
    import openai

    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    response = httpx.Response(401, request=request)

    class Failing(FakeOpenAISDK):
        async def _create(self, **kwargs):
            raise openai.AuthenticationError(
                "Incorrect API key provided: sk-test", response=response, body=None
            )

    client = OpenAIClient("sk-test", "gpt-6-luna", sdk=Failing())
    with pytest.raises(ProviderAPIError) as info:
        async with llm.message_stream(client, {"model": "gpt-6-luna", "max_tokens": 10, "messages": []}):
            pass
    assert info.value.unbilled and "sk-test" not in info.value.message
    assert llm.rejected_unprocessed(info.value) and llm.describe_api_error(info.value) == info.value.message


# ---------------------------------------------------------------- Gemini client


class FakeGeminiSDK:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content_stream=self._stream))

    async def _stream(self, *, model, contents, config):
        self.requests.append({"model": model, "contents": contents, "config": config})
        return _AsyncList(self.responses.pop(0))


def _gchunk(parts, finish=None, usage=None):
    candidate = SimpleNamespace(content=SimpleNamespace(parts=parts), finish_reason=finish)
    return SimpleNamespace(
        candidates=[candidate], usage_metadata=usage, model_version=None, prompt_feedback=None
    )


def _gusage(prompt, output, thoughts=0, cached=0):
    return SimpleNamespace(
        prompt_token_count=prompt,
        candidates_token_count=output,
        thoughts_token_count=thoughts,
        cached_content_token_count=cached,
    )


async def test_runtime_runs_a_tool_loop_on_gemini_and_returns_the_thought_signature(session, project, agents):
    call = SimpleNamespace(id=None, name="get_project_state", args={})
    sdk = FakeGeminiSDK(
        [
            _gchunk([SimpleNamespace(text="thinking...", thought=True, function_call=None)]),
            _gchunk(
                [SimpleNamespace(text=None, thought=False, function_call=call, thought_signature=b"sig-1")],
                finish="STOP",
                usage=_gusage(900, 40, thoughts=60),
            ),
        ],
        [
            _gchunk(
                [SimpleNamespace(text="Looks fine.", thought=False, function_call=None)],
                finish="STOP",
                usage=_gusage(1200, 20),
            )
        ],
    )
    client = GeminiClient("key", "gemini-4-hydrogen", sdk=sdk)
    client.own_key = True
    events = [
        e
        async for e in AgentRuntime(client_factory=lambda: client).run(
            "mentor", project_id=project.id, task="?"
        )
    ]
    run = session.get(AgentRun, events[0]["data"]["run_id"])
    assert run.status == "done" and run.final_text == "Looks fine." and run.model == "gemini-4-hydrogen"
    assert run.output_tokens == 40 + 60 + 20  # thinking tokens are billed as output
    texts = [e["data"]["delta"] for e in events if e["type"] == "text"]
    assert "thinking..." not in "".join(texts)  # thought summaries are not shown as the answer
    second = sdk.requests[1]
    model_turn = next(c for c in second["contents"] if c.role == "model")
    part = model_turn.parts[0]
    assert part.function_call.name == "get_project_state" and part.thought_signature == b"sig-1"
    answer = second["contents"][-1].parts[0].function_response
    assert answer.name == "get_project_state" and "today" in answer.response["result"]
    assert second["config"].tools[0].function_declarations[0].name


def test_new_student_starts_in_demo_mode(session, client):
    user = make_user(session, "new@uni.test")
    assert client.get("/api/account/ai-key", headers=auth(user)).json()["key"] is None


# ---------------------------------------------------------------- follow-ups: unreadable keys, Gemini


def test_a_saved_key_the_server_cannot_open_is_reported_unusable(
    client, session, student, secret, monkeypatch
):
    user_keys.save(session, student.id, "openai", "gpt-6-luna", KEY)
    assert client.get("/api/account/ai-key", headers=auth(student)).json()["key"]["usable"] is True
    # The secret changed since the key was saved: the row is there but nothing can decrypt it.
    monkeypatch.setattr(llm.get_settings(), "key_encryption_secret", "another-secret-" + "y" * 40)
    body = client.get("/api/account/ai-key", headers=auth(student)).json()
    assert body["key"]["usable"] is False and body["key"]["last4"] == "WXYZ"
    assert llm.has_live_llm(session, student.id) is False  # runs replay recordings, and the UI says why
    # The secret was removed or is too short: storage is off, the saved key cannot be used either.
    monkeypatch.setattr(llm.get_settings(), "key_encryption_secret", None)
    body = client.get("/api/account/ai-key", headers=auth(student)).json()
    assert body["storage_configured"] is False and body["key"]["usable"] is False


def test_switching_model_checks_the_key_can_use_it(
    client, session, student, secret, accept_keys, monkeypatch
):
    client.put("/api/account/ai-key", json={"provider": "gemini", "api_key": KEY}, headers=auth(student))
    accept_keys.clear()
    res = client.patch("/api/account/ai-key", json={"model": "gemini-3.5-flash-lite"}, headers=auth(student))
    assert res.status_code == 200 and res.json()["key"]["model"] == "gemini-3.5-flash-lite"
    assert accept_keys == [("gemini", "gemini-3.5-flash-lite")]

    async def refuse(provider, api_key, model):
        raise ProviderAPIError(
            provider, "Gemini does not know this model, or your key has no access to it.", 404, True
        )

    monkeypatch.setattr(llm, "validate_key", refuse)
    res = client.patch("/api/account/ai-key", json={"model": "gemini-3.8-flash"}, headers=auth(student))
    assert res.status_code == 400 and "no access" in res.json()["detail"] and KEY not in res.text
    session.expire_all()
    assert user_keys.load(session, student.id).model == "gemini-3.5-flash-lite"  # unchanged


def test_switching_model_of_an_unreadable_key_asks_to_save_it_again(
    client, session, student, secret, monkeypatch
):
    user_keys.save(session, student.id, "gemini", "gemini-4-hydrogen", KEY)
    monkeypatch.setattr(llm.get_settings(), "key_encryption_secret", "another-secret-" + "y" * 40)
    res = client.patch("/api/account/ai-key", json={"model": "gemini-3.5-flash-lite"}, headers=auth(student))
    assert res.status_code == 409 and "save it again" in res.json()["detail"]


async def test_gemini_malformed_tool_call_fails_the_run_instead_of_an_empty_answer(session, project, agents):
    sdk = FakeGeminiSDK([_gchunk([], finish="MALFORMED_FUNCTION_CALL", usage=_gusage(500, 0))])
    client = GeminiClient("key", "gemini-4-hydrogen", sdk=sdk)
    client.own_key = True
    events = [
        e
        async for e in AgentRuntime(client_factory=lambda: client).run(
            "mentor", project_id=project.id, task="?"
        )
    ]
    run = session.get(AgentRun, events[0]["data"]["run_id"])
    assert run.status != "done" and run.final_text in (None, "")
    assert "malformed tool call" in (run.error or "")


async def test_gemini_malformed_tool_call_after_some_text_is_still_an_error():
    sdk = FakeGeminiSDK(
        [
            _gchunk(
                [SimpleNamespace(text="I will update it.", thought=False, function_call=None)],
                "MALFORMED_FUNCTION_CALL",
            )
        ]
    )
    client = GeminiClient("k", "gemini-4-hydrogen", sdk=sdk)
    with pytest.raises(ProviderAPIError, match="malformed tool call"):
        async with llm.message_stream(
            client, {"model": "gemini-4-hydrogen", "max_tokens": 50, "messages": []}
        ) as stream:
            await stream.get_final_message()


async def test_gemini_counts_tool_use_prompt_tokens_as_input():
    usage = _gusage(100, 5)
    usage.tool_use_prompt_token_count = 40
    client = GeminiClient(
        "k",
        "gemini-4-hydrogen",
        sdk=FakeGeminiSDK(
            [_gchunk([SimpleNamespace(text="Ok.", thought=False, function_call=None)], "STOP", usage)]
        ),
    )
    async with llm.message_stream(
        client, {"model": "gemini-4-hydrogen", "max_tokens": 50, "messages": []}
    ) as stream:
        message = await stream.get_final_message()
    assert message.usage.input_tokens == 140


def test_recordings_show_no_course_details():
    data = recorded.recordings()
    assert "course" not in data["redactions_note"].lower()
    assert "Course:" not in json.dumps(data)


# ---------------------------------------------------------------- review 2: buckets, real validation


def test_model_switches_cannot_lock_a_user_out_of_saving_a_key(client, session, student, secret, accept_keys):
    from app.api.account import KEY_SAVES_PER_WINDOW

    client.put("/api/account/ai-key", json={"provider": "gemini", "api_key": KEY}, headers=auth(student))
    for _ in range(KEY_SAVES_PER_WINDOW + 2):  # use up (and pass) the model-switch limit
        client.patch("/api/account/ai-key", json={"model": "gemini-3.5-flash-lite"}, headers=auth(student))
    res = client.put(
        "/api/account/ai-key", json={"provider": "openai", "api_key": KEY}, headers=auth(student)
    )
    assert res.status_code == 200, res.text


async def test_openai_key_check_is_a_one_token_generation():
    import httpx
    import openai

    calls = []

    class Sdk:
        def __init__(self, error=None):
            self.error = error
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
            self.models = SimpleNamespace(retrieve=self._retrieve)

        async def _create(self, **kwargs):
            calls.append(kwargs)
            if self.error:
                raise self.error
            return SimpleNamespace(choices=[])

        async def _retrieve(self, model):
            raise AssertionError("metadata only is not enough: the key must be able to generate")

    from app.agents.providers import openai_client

    await openai_client.validate("sk-test", "gpt-6-luna", sdk=Sdk())
    assert calls[0]["model"] == "gpt-6-luna" and calls[0]["max_completion_tokens"] == 1
    assert not calls[0].get("stream")
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    denied = openai.PermissionDeniedError(
        "You have insufficient permissions for this operation: sk-test",
        response=httpx.Response(403, request=request),
        body=None,
    )
    with pytest.raises(ProviderAPIError) as info:
        await openai_client.validate("sk-test", "gpt-6-luna", sdk=Sdk(denied))
    assert "sk-test" not in info.value.message and info.value.status_code == 403


async def test_gemini_key_check_is_a_one_token_generation():
    from google.genai import errors as genai_errors

    from app.agents.providers import gemini_client

    calls = []

    class Sdk:
        def __init__(self, error=None):
            self.error = error
            self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._generate, get=self._get))

        async def _generate(self, *, model, contents, config):
            calls.append({"model": model, "config": config})
            if self.error:
                raise self.error
            return SimpleNamespace(candidates=[])

        async def _get(self, model):
            raise AssertionError("metadata only is not enough: the key must be able to generate")

    await gemini_client.validate("k", "gemini-4-hydrogen", sdk=Sdk())
    assert calls[0]["model"] == "gemini-4-hydrogen" and calls[0]["config"].max_output_tokens == 1
    denied = genai_errors.ClientError(
        403, {"error": {"code": 403, "message": "Permission denied", "status": "PERMISSION_DENIED"}}
    )
    with pytest.raises(ProviderAPIError) as info:
        await gemini_client.validate("k", "gemini-4-hydrogen", sdk=Sdk(denied))
    assert "rejected the API key" in info.value.message
