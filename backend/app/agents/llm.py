"""Model clients (each user's own key) and the one way to open a model stream.

A web request never uses a server key: ``client_for_user`` builds the client from the signed-in user's own
Anthropic, OpenAI or Gemini key (``app.services.user_keys``) and raises ``NoUserKeyError`` when there is none
(the routes then replay a recorded run instead). ``server_client`` reads ANTHROPIC_API_KEY for the offline
owner tools in ``app.cli`` only.

Everything that talks to the model goes through ``get_client()`` so tests (and the demo, if ever needed) can
inject a fake with the same ``client.messages.stream(...)`` / ``client.beta.messages.stream(...)`` interface
via ``set_client_factory``, and opens its stream with ``message_stream()`` so refusal fallbacks are applied
on every request path.

Called by: app.agents.runtime, app.services.checkin, app.services.spend_ledger, app.api.agents_routes,
    app.agents.fake_llm, app.main (health), app.cli.
Calls: the anthropic SDK (AsyncAnthropic), app.config (ANTHROPIC_API_KEY).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import anthropic

from app.agents.providers.common import ProviderAPIError
from app.config import get_settings

log = logging.getLogger(__name__)

# Server-side refusal fallback (beta): when the model's safety classifiers decline a request, the API re-runs
# it on the fallback model Anthropic recommends for that refusal category, inside the same call. Claude
# Haiku 5.5 has no server-side fallback, so it keeps the plain Messages API.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = frozenset({"claude-opus-5-5", "claude-sonnet-5-5"})

MISSING_KEY_MESSAGE = "ANTHROPIC_API_KEY is not set. Add it to the backend environment to enable the agents."


NO_USER_KEY_MESSAGE = (
    "No API key is saved for your account. Add your own Claude, OpenAI or Gemini key in Settings to run the "
    "agents live."
)


class LLMNotConfiguredError(RuntimeError):
    """Raised when an agent run is requested but no API key is configured."""


class NoUserKeyError(LLMNotConfiguredError):
    """The signed-in user has saved no API key (or it cannot be read): demo mode."""


ClientFactory = Callable[[], Any]

_factory_override: ClientFactory | None = None
_cached: tuple[str, Any] | None = None


def set_client_factory(factory: ClientFactory | None) -> None:
    """Install a client factory (tests use a scripted fake). ``None`` restores the real client."""
    global _factory_override
    _factory_override = factory


def factory_installed() -> bool:
    return _factory_override is not None


def llm_configured() -> bool:
    return _factory_override is not None or bool(get_settings().anthropic_api_key)


def is_scripted(client: Any) -> bool:
    """True for the LLM_FAKE scripted client: it calls no model, so its runs cost $0 and bill 0 tokens."""
    return getattr(client, "scripted", False) is True


def get_client() -> Any:
    """The installed fake, else the owner's server client (owner tools only; see ``server_client``)."""
    if _factory_override is not None:
        return _factory_override()
    return server_client()


def server_client() -> Any:
    """``anthropic.AsyncAnthropic`` on ANTHROPIC_API_KEY (reused per key). Only ``app.cli`` uses it."""
    global _cached
    key = get_settings().anthropic_api_key
    if not key:
        raise LLMNotConfiguredError(MISSING_KEY_MESSAGE)
    if _cached is None or _cached[0] != key:
        _cached = (key, _build_client(key))
    return _cached[1]


class UserAnthropicClient:
    """The Anthropic SDK client on a user's own key, with the model they picked."""

    provider = "anthropic"
    own_key = True

    def __init__(self, api_key: str, model: str):
        sdk = _build_client(api_key)
        self.messages = sdk.messages
        self.beta = sdk.beta
        self.model_override = model


def has_live_llm(session: Any, user_id: int | None) -> bool:
    """True when ``user_id``'s runs can call a model: they saved a key (or a test/LLM_FAKE client is in)."""
    from app.services import public_demo, user_keys

    if public_demo.is_demo_user_id(session, user_id):  # the public demo replays recordings, never a model
        return False
    return _factory_override is not None or user_keys.has_key(session, user_id)


def client_for_user(session: Any, user_id: int | None) -> Any:
    """A client on the user's own key and provider, with their model as ``model_override``.

    Never falls back to a server key: with no saved key this raises NoUserKeyError.
    """
    from app.services import public_demo, user_keys

    if public_demo.is_demo_user_id(session, user_id):
        raise NoUserKeyError(NO_USER_KEY_MESSAGE)
    if _factory_override is not None:
        return _factory_override()
    stored = user_keys.load(session, user_id)
    if stored is None:
        raise NoUserKeyError(NO_USER_KEY_MESSAGE)
    return build_user_client(stored.provider, stored.api_key, stored.model)


def build_user_client(provider: str, api_key: str, model: str) -> Any:
    if provider == "anthropic":
        return UserAnthropicClient(api_key, model)
    if provider == "openai":
        from app.agents.providers.openai_client import OpenAIClient

        client: Any = OpenAIClient(api_key, model)
    elif provider == "gemini":
        from app.agents.providers.gemini_client import GeminiClient

        client = GeminiClient(api_key, model)
    else:
        raise NoUserKeyError(f"Unknown provider {provider!r}. Save your key again in Settings.")
    client.own_key = True
    return client


async def validate_key(provider: str, api_key: str, model: str) -> None:
    """Check a key with a one-token generation on the chosen model (a few tokens, billed to that key), so a
    key that cannot generate with the model fails at save time. Raises ProviderAPIError."""
    if provider == "openai":
        from app.agents.providers import openai_client

        await openai_client.validate(api_key, model)
        return
    if provider == "gemini":
        from app.agents.providers import gemini_client

        await gemini_client.validate(api_key, model)
        return
    client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=0, timeout=20)
    try:
        await client.messages.create(
            model=model, max_tokens=1, messages=[{"role": "user", "content": "Reply with OK."}]
        )
    except anthropic.APIError as exc:
        raise ProviderAPIError(
            "anthropic", describe_api_error(exc), getattr(exc, "status_code", None)
        ) from None


def forget_client() -> None:
    """Drop the cached real client: its connection pool belongs to the event loop that first used it, so a
    caller that runs each request on a new loop (``python -m app.cli demo-run``) needs a fresh one."""
    global _cached
    _cached = None


def _build_client(key: str, **options: Any) -> Any:
    """The real client, with SDK retries off: the SDK would resend a timed-out or 5xx request by itself, and
    each attempt may be billed while the spend ledger reserved for (and settles) one. A failed call fails
    the turn instead; the student can send it again, which reserves again."""
    return anthropic.AsyncAnthropic(api_key=key, max_retries=0, **options)


def describe_api_error(exc: Exception) -> str:
    """A short, user-safe message for an SDK error (most specific class first)."""
    if isinstance(exc, ProviderAPIError):
        return exc.message
    if isinstance(exc, anthropic.AuthenticationError):
        return "The Anthropic API rejected the API key (authentication failed). Check your key in Settings."
    if isinstance(exc, anthropic.NotFoundError):
        return "The Anthropic API does not know this model, or your key has no access to it."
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


# HTTP statuses where the API refused the request outright and processed (and billed) nothing.
UNPROCESSED_STATUSES = frozenset({400, 401, 403, 404, 413, 422, 429})


def rejected_unprocessed(exc: BaseException) -> bool:
    """True only for a definite refusal (a 4xx above) on the SDK's first attempt.

    A network failure, a timeout or a 5xx may come after the API processed the request. The client is built
    without SDK retries; the header check still treats any retried request (``x-stainless-retry-count``
    above 0) as possibly following a billed attempt.
    """
    if isinstance(exc, ProviderAPIError):
        return exc.unbilled
    if not isinstance(exc, anthropic.APIStatusError) or exc.status_code not in UNPROCESSED_STATUSES:
        return False
    return exc.response.request.headers.get("x-stainless-retry-count") == "0"


def _fallbacks_rejected(exc: Exception) -> bool:
    return isinstance(exc, anthropic.BadRequestError) and "fallback" in _message(exc).lower()


class message_stream:  # noqa: N801 - used like the SDK's own ``async with client.messages.stream(...)``
    """``async with message_stream(client, request) as stream``: the request with refusal fallbacks.

    Opus and Sonnet requests go through ``client.beta.messages.stream`` with ``fallbacks="default"``. If the
    API rejects that parameter with a definite first-attempt 400 naming fallbacks (e.g. a key or region
    without the beta), nothing was processed, so the request is sent once more without it and a warning is
    logged. Any other error, including that 400 on a retried request, propagates unchanged. The pair is then
    free only if the plain request is a definite rejection too (``rejected_unprocessed`` on its error).
    """

    def __init__(self, client: Any, request: dict[str, Any]):
        self._client = client
        self._request = request
        self._manager: Any = None

    async def __aenter__(self) -> Any:
        if self._request.get("model") in FALLBACK_MODELS:
            manager = self._client.beta.messages.stream(
                **self._request, betas=[FALLBACK_BETA], fallbacks="default"
            )
            try:
                stream = await manager.__aenter__()
            except anthropic.BadRequestError as exc:
                if not (_fallbacks_rejected(exc) and rejected_unprocessed(exc)):
                    raise
                log.warning(
                    "The API rejected server-side refusal fallbacks for %s (%s); sending the request "
                    "without them",
                    self._request.get("model"),
                    _message(exc),
                )
            else:
                self._manager = manager
                return stream
        self._manager = self._client.messages.stream(**self._request)
        return await self._manager.__aenter__()

    async def __aexit__(self, *exc_info: Any) -> Any:
        return await self._manager.__aexit__(*exc_info)


# Errors the runtime catches around a model call, most specific first.
API_ERRORS: tuple[type[Exception], ...] = (
    ProviderAPIError,
    anthropic.AuthenticationError,
    anthropic.RateLimitError,
    anthropic.APIStatusError,
    anthropic.APIConnectionError,
)
