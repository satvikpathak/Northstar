"""OpenAI behind the Anthropic-shaped client interface the runtime uses (Chat Completions, streamed).

``OpenAIClient(key).messages.stream(**request)`` takes the runtime's Messages request and returns an async
context manager: iterate it for ``text`` events, then ``await stream.get_final_message()`` for content blocks,
stop reason and usage. Tool schemas become OpenAI function tools; ``tool_use``/``tool_result`` blocks become
assistant ``tool_calls`` and ``tool`` messages. ``thinking``, ``output_config`` and ``cache_control`` have no
equivalent here and are dropped (OpenAI reasons and caches long prompts by itself).
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import openai

from app.agents.providers.common import (
    UNBILLED_STATUSES,
    FinalMessage,
    ProviderAPIError,
    TextBlock,
    TextEvent,
    ToolUseBlock,
    Usage,
    blocks,
    get,
    parse_arguments,
    system_text,
    tool_result_text,
)

PROVIDER = "openai"

STOP_REASONS = {
    "stop": "end_turn",
    "length": "max_tokens",
    "content_filter": "refusal",
    "tool_calls": "tool_use",
}


def to_openai_messages(system: Any, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    text = system_text(system)
    if text:
        out.append({"role": "system", "content": text})
    for message in messages:
        role = message["role"]
        content = blocks(message.get("content"))
        if role == "assistant":
            texts = [str(get(b, "text", "")) for b in content if get(b, "type") == "text"]
            calls = [
                {
                    "id": get(b, "id"),
                    "type": "function",
                    "function": {
                        "name": get(b, "name"),
                        "arguments": get(b, "input")
                        if isinstance(get(b, "input"), str)
                        else json.dumps(get(b, "input") or {}),
                    },
                }
                for b in content
                if get(b, "type") == "tool_use"
            ]
            entry: dict[str, Any] = {"role": "assistant", "content": "".join(texts) or None}
            if calls:
                entry["tool_calls"] = calls
            out.append(entry)
            continue
        # A user turn: tool results first (they must follow the assistant's tool_calls), then any text.
        for b in content:
            if get(b, "type") == "tool_result":
                result = tool_result_text(b)
                if get(b, "is_error"):
                    result = f"Error: {result}"
                out.append({"role": "tool", "tool_call_id": get(b, "tool_use_id"), "content": result})
        texts = [str(get(b, "text", "")) for b in content if get(b, "type") == "text"]
        if texts:
            out.append({"role": "user", "content": "\n\n".join(texts)})
    return out


def to_openai_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
            },
        }
        for t in tools or []
    ]


def to_provider_error(exc: Exception, *, started: bool) -> ProviderAPIError:
    if isinstance(exc, openai.AuthenticationError):
        return ProviderAPIError(
            PROVIDER, "OpenAI rejected the API key. Check it in Settings.", 401, not started
        )
    if isinstance(exc, openai.PermissionDeniedError):
        message = "OpenAI refused access to this model with your key (permission denied)."
        return ProviderAPIError(PROVIDER, message, 403, not started)
    if isinstance(exc, openai.NotFoundError):
        message = "OpenAI does not know this model, or your key has no access to it."
        return ProviderAPIError(PROVIDER, message, 404, not started)
    if isinstance(exc, openai.RateLimitError):
        message = "OpenAI is rate limiting your key, or its quota is used up. Wait a minute or check billing."
        return ProviderAPIError(PROVIDER, message, 429, not started)
    if isinstance(exc, openai.APIStatusError):
        code = exc.status_code
        message = f"OpenAI returned HTTP {code}: {str(getattr(exc, 'message', '') or exc)[:300]}"
        return ProviderAPIError(PROVIDER, message, code, not started and code in UNBILLED_STATUSES)
    if isinstance(exc, openai.APIConnectionError):
        return ProviderAPIError(PROVIDER, "Could not reach the OpenAI API (network error or timeout).")
    return ProviderAPIError(PROVIDER, f"Unexpected OpenAI error: {type(exc).__name__}")


class _Stream:
    def __init__(self, sdk: Any, request: dict[str, Any]):
        self._sdk = sdk
        self._request = request
        self._response: Any = None
        self._text: list[str] = []
        self._calls: dict[int, dict[str, str]] = {}
        self._finish: str | None = None
        self._usage = Usage()
        self._model = request["model"]
        self._read = False

    async def __aenter__(self) -> _Stream:
        request = self._request
        kwargs: dict[str, Any] = {
            "model": request["model"],
            "messages": to_openai_messages(request.get("system"), request["messages"]),
            "max_completion_tokens": request["max_tokens"],
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        tools = to_openai_tools(request.get("tools"))
        if tools:
            kwargs["tools"] = tools
        try:
            self._response = await self._sdk.chat.completions.create(**kwargs)
        except openai.OpenAIError as exc:
            raise to_provider_error(exc, started=False) from None
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        close = getattr(self._response, "close", None)
        if close is not None:
            await close()

    def __aiter__(self) -> Any:
        return self._events()

    async def _events(self) -> Any:
        self._read = True
        try:
            async for chunk in self._response:
                usage = getattr(chunk, "usage", None)
                if usage is not None:
                    details = getattr(usage, "prompt_tokens_details", None)
                    cached = int(getattr(details, "cached_tokens", 0) or 0) if details is not None else 0
                    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
                    self._usage = Usage(
                        input_tokens=max(prompt - cached, 0),
                        output_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
                        cache_read_input_tokens=cached,
                    )
                if getattr(chunk, "model", None):
                    self._model = chunk.model
                for choice in getattr(chunk, "choices", None) or []:
                    delta = choice.delta
                    if getattr(delta, "content", None):
                        self._text.append(delta.content)
                        yield TextEvent(delta.content)
                    for call in getattr(delta, "tool_calls", None) or []:
                        slot = self._calls.setdefault(call.index, {"id": "", "name": "", "arguments": ""})
                        if call.id:
                            slot["id"] = call.id
                        function = getattr(call, "function", None)
                        if function is not None:
                            slot["name"] += function.name or ""
                            slot["arguments"] += function.arguments or ""
                    if choice.finish_reason:
                        self._finish = choice.finish_reason
        except openai.OpenAIError as exc:
            raise to_provider_error(exc, started=True) from None

    async def get_final_message(self) -> FinalMessage:
        if not self._read:  # a caller that wants only the final message: read the stream first
            async for _ in self._events():
                pass
        content: list[Any] = []
        if self._text:
            content.append(TextBlock("".join(self._text)))
        for _, call in sorted(self._calls.items()):
            content.append(
                ToolUseBlock(
                    id=call["id"] or f"call_{uuid.uuid4().hex[:12]}",
                    name=call["name"],
                    input=parse_arguments(call["arguments"]),
                )
            )
        stop = STOP_REASONS.get(self._finish or "stop", "end_turn")
        if self._calls and stop == "end_turn":
            stop = "tool_use"
        return FinalMessage(model=self._model, content=content, stop_reason=stop, usage=self._usage)


class _Messages:
    def __init__(self, sdk: Any):
        self._sdk = sdk

    def stream(self, **request: Any) -> _Stream:
        return _Stream(self._sdk, request)


class OpenAIClient:
    provider = PROVIDER

    def __init__(self, api_key: str, model: str, sdk: Any = None):
        # No SDK retries: a resent request may be billed twice while the ledger reserved for one.
        self._sdk = sdk or openai.AsyncOpenAI(api_key=api_key, max_retries=0)
        self.model_override = model
        self.messages = _Messages(self._sdk)


async def validate(api_key: str, model: str, sdk: Any = None) -> None:
    """A one-token generation with ``model``: the key works and may generate with it (a key that can only
    read model metadata fails here, at save time). Costs a few tokens on the user's key. Raises
    ProviderAPIError with a user-safe message otherwise."""
    client = sdk or openai.AsyncOpenAI(api_key=api_key, max_retries=0, timeout=20)
    try:
        await client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": "Reply with OK."}], max_completion_tokens=1
        )
    except openai.OpenAIError as exc:
        raise to_provider_error(exc, started=False) from None
