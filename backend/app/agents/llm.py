"""Claude client factory.

Everything that talks to the model goes through ``get_client()`` so tests (and the demo, if ever needed) can
inject a fake with the same ``client.messages.stream(...)`` interface via ``set_client_factory``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import anthropic

from app.config import get_settings

MISSING_KEY_MESSAGE = "ANTHROPIC_API_KEY is not set. Add it to the backend environment to enable the agents."


class LLMNotConfiguredError(RuntimeError):
    """Raised when an agent run is requested but no API key is configured."""


ClientFactory = Callable[[], Any]

_factory_override: ClientFactory | None = None
_cached: tuple[str, Any] | None = None


def set_client_factory(factory: ClientFactory | None) -> None:
    """Install a client factory (tests use a scripted fake). ``None`` restores the real client."""
    global _factory_override
    _factory_override = factory


def llm_configured() -> bool:
    return _factory_override is not None or bool(get_settings().anthropic_api_key)


def get_client() -> Any:
    """Return an ``anthropic.AsyncAnthropic`` (one per API key, reused) or the installed fake."""
    global _cached
    if _factory_override is not None:
        return _factory_override()
    key = get_settings().anthropic_api_key
    if not key:
        raise LLMNotConfiguredError(MISSING_KEY_MESSAGE)
    if _cached is None or _cached[0] != key:
        _cached = (key, anthropic.AsyncAnthropic(api_key=key))
    return _cached[1]


def describe_api_error(exc: Exception) -> str:
    """A short, user-safe message for an SDK error (most specific class first)."""
    if isinstance(exc, anthropic.AuthenticationError):
        return "The Anthropic API rejected the API key (authentication failed). Check ANTHROPIC_API_KEY."
    if isinstance(exc, anthropic.RateLimitError):
        return "The Anthropic API is rate limiting requests. Wait a minute and try again."
    if isinstance(exc, anthropic.APIStatusError):
        request_id = getattr(exc, "request_id", None)
        suffix = f" (request id {request_id})" if request_id else ""
        return f"The Anthropic API returned HTTP {exc.status_code}: {_message(exc)}{suffix}"
    if isinstance(exc, anthropic.APIConnectionError):
        return "Could not reach the Anthropic API (network error or timeout)."
    return f"Unexpected model error: {type(exc).__name__}"


def _message(exc: Exception) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    return msg[:300]


# Errors the runtime catches around a model call, most specific first.
API_ERRORS: tuple[type[Exception], ...] = (
    anthropic.AuthenticationError,
    anthropic.RateLimitError,
    anthropic.APIStatusError,
    anthropic.APIConnectionError,
)
