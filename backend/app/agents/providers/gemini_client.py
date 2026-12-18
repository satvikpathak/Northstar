"""Google Gemini behind the Anthropic-shaped client interface the runtime uses (google-genai, streamed).

Tool schemas become function declarations (their JSON Schema is passed as is); ``tool_use`` and
``tool_result`` blocks become ``function_call`` and ``function_response`` parts. Gemini's thought signature on
a function call is kept on the ``ToolUseBlock`` and sent back with it on the next turn, as the API requires.
``thinking``, ``output_config`` and ``cache_control`` have no equivalent and are dropped (Gemini thinks and
caches by itself).
"""

from __future__ import annotations

import uuid
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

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
    system_text,
    tool_result_text,
)

PROVIDER = "gemini"

REFUSALS = frozenset({"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"})
# The model tried to call a tool but the call could not be used: an error, never an empty "done" answer.
BAD_TOOL_CALLS = frozenset({"MALFORMED_FUNCTION_CALL", "UNEXPECTED_TOOL_CALL", "TOO_MANY_TOOL_CALLS"})


def to_gemini_contents(messages: list[dict[str, Any]]) -> list[types.Content]:
    contents: list[types.Content] = []
    names: dict[str, str] = {}  # tool_use id -> tool name (a function response must name its function)
    for message in messages:
        parts: list[types.Part] = []
        for b in blocks(message.get("content")):
            kind = get(b, "type")
            if kind == "text" and get(b, "text"):
                parts.append(types.Part(text=str(get(b, "text"))))
            elif kind == "tool_use":
                names[get(b, "id")] = get(b, "name")
                args = get(b, "input")
                parts.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            id=get(b, "id"), name=get(b, "name"), args=args if isinstance(args, dict) else {}
                        ),
                        thought_signature=get(b, "signature"),
                    )
                )
            elif kind == "tool_result":
                call_id = get(b, "tool_use_id")
                key = "error" if get(b, "is_error") else "result"
                parts.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=call_id, name=names.get(call_id, "tool"), response={key: tool_result_text(b)}
                        )
                    )
                )
        if parts:
            contents.append(
                types.Content(role="model" if message["role"] == "assistant" else "user", parts=parts)
            )
    return contents


def to_gemini_config(request: dict[str, Any]) -> types.GenerateContentConfig:
    declarations = [
        types.FunctionDeclaration(
            name=t["name"],
            description=t.get("description", ""),
            parameters_json_schema=t.get("input_schema") or {"type": "object", "properties": {}},
        )
        for t in request.get("tools") or []
    ]
    return types.GenerateContentConfig(
        system_instruction=system_text(request.get("system")) or None,
        max_output_tokens=request["max_tokens"],
        tools=[types.Tool(function_declarations=declarations)] if declarations else None,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )


def to_provider_error(exc: Exception, *, started: bool) -> ProviderAPIError:
    if isinstance(exc, genai_errors.APIError):
        code = int(getattr(exc, "code", 0) or 0)
        if code in (401, 403) or "API key" in str(getattr(exc, "message", "")):
            message = "Gemini rejected the API key, or it has no access to this model. Check it in Settings."
        elif code == 404:
            message = "Gemini does not know this model, or your key has no access to it."
        elif code == 429:
            message = (
                "Gemini is rate limiting your key, or its quota is used up. Wait a minute or check billing."
            )
        else:
            message = f"Gemini returned HTTP {code}: {str(getattr(exc, 'message', '') or exc)[:300]}"
        return ProviderAPIError(PROVIDER, message, code or None, not started and code in UNBILLED_STATUSES)
    if isinstance(exc, OSError | TimeoutError) or type(exc).__module__.startswith("httpx"):
        return ProviderAPIError(PROVIDER, "Could not reach the Gemini API (network error or timeout).")
    return ProviderAPIError(PROVIDER, f"Unexpected Gemini error: {type(exc).__name__}")


class _Stream:
    def __init__(self, sdk: Any, request: dict[str, Any]):
        self._sdk = sdk
        self._request = request
        self._iterator: Any = None
        self._text: list[str] = []
        self._calls: list[ToolUseBlock] = []
        self._finish: str | None = None
        self._blocked = False
        self._usage = Usage()
        self._model = request["model"]
        self._read = False

    async def __aenter__(self) -> _Stream:
        try:
            self._iterator = await self._sdk.aio.models.generate_content_stream(
                model=self._request["model"],
                contents=to_gemini_contents(self._request["messages"]),
                config=to_gemini_config(self._request),
            )
        except Exception as exc:  # noqa: BLE001 - every SDK failure becomes a user-safe ProviderAPIError
            raise to_provider_error(exc, started=False) from None
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        close = getattr(self._iterator, "aclose", None)
        if close is not None:
            await close()

    def __aiter__(self) -> Any:
        return self._events()

    async def _events(self) -> Any:
        self._read = True
        try:
            async for chunk in self._iterator:
                meta = getattr(chunk, "usage_metadata", None)
                if meta is not None:
                    cached = int(getattr(meta, "cached_content_token_count", 0) or 0)
                    prompt = int(getattr(meta, "prompt_token_count", 0) or 0)
                    output = int(getattr(meta, "candidates_token_count", 0) or 0)
                    thoughts = int(getattr(meta, "thoughts_token_count", 0) or 0)
                    tool_prompt = int(getattr(meta, "tool_use_prompt_token_count", 0) or 0)
                    self._usage = Usage(
                        input_tokens=max(prompt - cached, 0) + tool_prompt,
                        output_tokens=output + thoughts,  # thinking tokens are billed as output
                        cache_read_input_tokens=cached,
                    )
                if getattr(chunk, "model_version", None):
                    self._model = chunk.model_version
                feedback = getattr(chunk, "prompt_feedback", None)
                if feedback is not None and getattr(feedback, "block_reason", None):
                    self._blocked = True
                for candidate in getattr(chunk, "candidates", None) or []:
                    if getattr(candidate, "finish_reason", None):
                        reason = candidate.finish_reason
                        self._finish = str(getattr(reason, "name", reason))
                    content = getattr(candidate, "content", None)
                    for part in getattr(content, "parts", None) or []:
                        call = getattr(part, "function_call", None)
                        if call is not None:
                            self._calls.append(
                                ToolUseBlock(
                                    id=call.id or f"call_{uuid.uuid4().hex[:12]}",
                                    name=call.name or "",
                                    input=dict(call.args or {}),
                                    signature=getattr(part, "thought_signature", None),
                                )
                            )
                        elif getattr(part, "text", None) and not getattr(part, "thought", False):
                            self._text.append(part.text)
                            yield TextEvent(part.text)
        except Exception as exc:  # noqa: BLE001
            raise to_provider_error(exc, started=True) from None

    async def get_final_message(self) -> FinalMessage:
        if not self._read:  # a caller that wants only the final message: read the stream first
            async for _ in self._events():
                pass
        content: list[Any] = []
        if self._text:
            content.append(TextBlock("".join(self._text)))
        content.extend(self._calls)
        if self._finish in BAD_TOOL_CALLS:
            # Even with some text or a parsed call: the turn the model meant did not come through intact.
            raise ProviderAPIError(
                PROVIDER,
                f"Gemini returned a malformed tool call ({self._finish}). Try again or pick another model.",
            )
        if self._calls:
            stop = "tool_use"
        elif self._blocked or self._finish in REFUSALS:
            stop = "refusal"
        elif self._finish == "MAX_TOKENS":
            stop = "max_tokens"
        else:
            stop = "end_turn"
        return FinalMessage(model=self._model, content=content, stop_reason=stop, usage=self._usage)


class _Messages:
    def __init__(self, sdk: Any):
        self._sdk = sdk

    def stream(self, **request: Any) -> _Stream:
        return _Stream(self._sdk, request)


class GeminiClient:
    provider = PROVIDER

    def __init__(self, api_key: str, model: str, sdk: Any = None):
        self._sdk = sdk or genai.Client(api_key=api_key)
        self.model_override = model
        self.messages = _Messages(self._sdk)


async def validate(api_key: str, model: str, sdk: Any = None) -> None:
    """A one-token generation with ``model``: the key works and may generate with it (a key that can only
    read model metadata fails here, at save time). Costs a few tokens on the user's key. Raises
    ProviderAPIError with a user-safe message otherwise."""
    client = sdk or genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=20_000))
    try:
        await client.aio.models.generate_content(
            model=model, contents="Reply with OK.", config=types.GenerateContentConfig(max_output_tokens=1)
        )
    except Exception as exc:  # noqa: BLE001
        raise to_provider_error(exc, started=False) from None
