"""A scripted stand-in for ``anthropic.AsyncAnthropic`` that replays turns through the streaming interface.

Each turn is a real ``anthropic.types.Message`` (a ``BetaMessage`` when it carries server-side fallback
data, so the runtime handles genuine SDK block objects) plus the stream events the SDK would emit for it:
raw ``content_block_delta`` events for thinking and text, and the SDK's high-level ``text`` events.

``client.messages.stream`` and ``client.beta.messages.stream`` share one script and one ``calls`` list;
``paths`` records which of the two each call used ("messages" or "beta").
"""

from __future__ import annotations

import copy
import itertools
from types import SimpleNamespace
from typing import Any

from anthropic.types import Message
from anthropic.types.beta import BetaMessage

_ids = itertools.count(1)


def thinking(text: str) -> dict[str, Any]:
    return {"type": "thinking", "thinking": text, "signature": "sig-" + str(next(_ids))}


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value, "citations": None}


def tool_use(name: str, input: dict[str, Any], id: str | None = None) -> dict[str, Any]:
    return {"type": "tool_use", "id": id or f"toolu_{next(_ids):04d}", "name": name, "input": input}


def fallback(
    from_model: str = "claude-opus-5-5", to_model: str = "claude-opus-4-8", category: str | None = "cyber"
) -> dict[str, Any]:
    """A server-side fallback boundary block."""
    return {
        "type": "fallback",
        "from": {"model": from_model},
        "to": {"model": to_model},
        "trigger": {"type": "refusal", "category": category},
    }


def iteration(
    model: str, input_tokens: int, output_tokens: int, kind: str = "message", cache_read: int = 0
) -> dict[str, Any]:
    """One ``usage.iterations`` entry; kind is "message" (a declined attempt) or "fallback_message"."""
    return {
        "type": kind,
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_input_tokens": cache_read,
        "cache_creation_input_tokens": 0,
    }


def turn(
    *blocks: dict[str, Any],
    stop: str = "end_turn",
    usage: tuple[int, int, int, int] = (100, 20, 0, 0),
    stop_details: dict[str, Any] | None = None,
    model: str = "claude-opus-5-5",
    iterations: list[dict[str, Any]] | None = None,
) -> Message | BetaMessage:
    if stop == "tool_use" and not any(b["type"] == "tool_use" for b in blocks):
        raise ValueError("a tool_use turn needs a tool_use block")
    data = {
        "id": f"msg_{next(_ids):04d}",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": list(blocks),
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage[0],
            "output_tokens": usage[1],
            "cache_read_input_tokens": usage[2],
            "cache_creation_input_tokens": usage[3],
        },
    }
    if stop_details is not None:
        data["stop_details"] = stop_details
    if iterations is not None:
        data["usage"]["iterations"] = iterations
    if iterations is not None or any(b["type"] == "fallback" for b in blocks):
        return BetaMessage.model_validate(data)
    return Message.model_validate(data)


def _events(message: Message) -> list[Any]:
    events: list[Any] = []
    for block in message.content:
        if block.type == "thinking":
            for chunk in _chunks(block.thinking):
                delta = SimpleNamespace(type="thinking_delta", thinking=chunk)
                events.append(SimpleNamespace(type="content_block_delta", delta=delta))
                events.append(SimpleNamespace(type="thinking", thinking=chunk))
        elif block.type == "text":
            for chunk in _chunks(block.text):
                delta = SimpleNamespace(type="text_delta", text=chunk)
                events.append(SimpleNamespace(type="content_block_delta", delta=delta))
                events.append(SimpleNamespace(type="text", text=chunk))
        elif block.type == "tool_use":
            events.append(SimpleNamespace(type="content_block_start", content_block=block))
            events.append(SimpleNamespace(type="input_json", partial_json="{}"))
        elif block.type == "fallback":  # no deltas: an ordinary start/stop pair
            events.append(SimpleNamespace(type="content_block_start", content_block=block))
            events.append(SimpleNamespace(type="content_block_stop", content_block=block))
    events.append(SimpleNamespace(type="message_stop", message=message))
    return events


def _chunks(value: str, size: int = 12) -> list[str]:
    return [value[i : i + size] for i in range(0, len(value), size)] or [""]


class FakeStream:
    def __init__(self, item: Message | BaseException):
        self.item = item

    async def __aenter__(self) -> FakeStream:
        if isinstance(self.item, BaseException):
            raise self.item
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for event in _events(self.item):  # type: ignore[arg-type]
            yield event

    async def get_final_message(self) -> Message:
        return self.item  # type: ignore[return-value]


def _plain(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True, by_alias=True)  # wire names, e.g. "from"
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return copy.deepcopy(value)


class FakeMessages:
    def __init__(self, turns: list[Message | BaseException]):
        self.turns = list(turns)
        self.calls: list[dict[str, Any]] = []
        self.paths: list[str] = []

    def stream(self, **kwargs: Any) -> FakeStream:
        return self._next("messages", kwargs)

    def _next(self, path: str, kwargs: dict[str, Any]) -> FakeStream:
        self.calls.append(_plain(kwargs))
        self.paths.append(path)
        if not self.turns:
            raise AssertionError("FakeAnthropic ran out of scripted turns")
        return FakeStream(self.turns.pop(0))


class FakeBetaMessages:
    """``client.beta.messages``: accepts ``betas`` and ``fallbacks`` and shares the script."""

    def __init__(self, messages: FakeMessages):
        self._messages = messages

    def stream(self, **kwargs: Any) -> FakeStream:
        return self._messages._next("beta", kwargs)


class FakeAnthropic:
    def __init__(self, *turns: Message | BaseException):
        self.messages = FakeMessages(list(turns))
        self.beta = SimpleNamespace(messages=FakeBetaMessages(self.messages))

    @property
    def paths(self) -> list[str]:
        return self.messages.paths
