"""Shared pieces of the OpenAI and Gemini clients: Anthropic-shaped results and the request reader."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# Statuses where the provider refused the request before doing (and billing) any work.
UNBILLED_STATUSES = frozenset({400, 401, 403, 404, 413, 422, 429})


class ProviderAPIError(Exception):
    """A provider SDK error, reduced to a user-safe message. It never carries the API key."""

    def __init__(self, provider: str, message: str, status_code: int | None = None, unbilled: bool = False):
        super().__init__(message)
        self.provider = provider
        self.message = message
        self.status_code = status_code
        # True only for a definite refusal before any output: then nothing was billed.
        self.unbilled = unbilled


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: Any  # a dict when the model wrote valid JSON arguments; the raw text otherwise
    type: str = "tool_use"
    # Gemini's thought signature for this call; it must be sent back with the call on the next turn.
    signature: bytes | None = None


@dataclass
class Usage:
    """Token counts in Anthropic's terms: ``input_tokens`` excludes cache reads, output includes reasoning."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class FinalMessage:
    model: str
    content: list[Any] = field(default_factory=list)
    stop_reason: str = "end_turn"
    usage: Usage = field(default_factory=Usage)
    stop_details: Any = None


@dataclass
class TextEvent:
    text: str
    type: str = "text"


def get(block: Any, key: str, default: Any = None) -> Any:
    """Read a field from a content block that may be a dict or an object."""
    if isinstance(block, dict):
        return block.get(key, default)
    return getattr(block, key, default)


def system_text(system: Any) -> str:
    if isinstance(system, str):
        return system
    return "\n\n".join(str(get(b, "text", "")) for b in system or [] if get(b, "type") == "text")


def blocks(content: Any) -> list[Any]:
    """A message's content as a list of blocks (a plain string becomes one text block)."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return list(content or [])


def tool_result_text(block: Any) -> str:
    content = get(block, "content", "")
    if isinstance(content, str):
        return content
    parts = []
    for item in content or []:
        parts.append(
            str(get(item, "text", "")) if get(item, "type") == "text" else json.dumps(item, default=str)
        )
    return "\n".join(parts)


def parse_arguments(raw: str) -> Any:
    """Tool-call arguments as a dict; else the raw text (the runtime then reports it)."""
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return raw
    return value if isinstance(value, dict) else raw
