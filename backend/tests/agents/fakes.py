"""A scripted stand-in for ``anthropic.AsyncAnthropic`` that replays turns through the streaming interface.

Each turn is a real ``anthropic.types.Message`` (so the runtime handles genuine SDK block objects) plus the
stream events the SDK would emit for it: raw ``content_block_delta`` events for thinking and text, and the
SDK's high-level ``text`` events.
"""

from __future__ import annotations

import copy
import itertools
from types import SimpleNamespace
from typing import Any

from anthropic.types import Message

_ids = itertools.count(1)


def thinking(text: str) -> dict[str, Any]:
    return {"type": "thinking", "thinking": text, "signature": "sig-" + str(next(_ids))}


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value, "citations": None}


def tool_use(name: str, input: dict[str, Any], id: str | None = None) -> dict[str, Any]:
    return {"type": "tool_use", "id": id or f"toolu_{next(_ids):04d}", "name": name, "input": input}


def turn(
    *blocks: dict[str, Any],
    stop: str = "end_turn",
    usage: tuple[int, int, int, int] = (100, 20, 0, 0),
    stop_details: dict[str, Any] | None = None,
) -> Message:
    if stop == "tool_use" and not any(b["type"] == "tool_use" for b in blocks):
        raise ValueError("a tool_use turn needs a tool_use block")
    data = {
        "id": f"msg_{next(_ids):04d}",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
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
        return value.model_dump(exclude_none=True)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return copy.deepcopy(value)


class FakeMessages:
    def __init__(self, turns: list[Message | BaseException]):
        self.turns = list(turns)
        self.calls: list[dict[str, Any]] = []

    def stream(self, **kwargs: Any) -> FakeStream:
        self.calls.append(_plain(kwargs))
        if not self.turns:
            raise AssertionError("FakeAnthropic ran out of scripted turns")
        return FakeStream(self.turns.pop(0))


class FakeAnthropic:
    def __init__(self, *turns: Message | BaseException):
        self.messages = FakeMessages(list(turns))
