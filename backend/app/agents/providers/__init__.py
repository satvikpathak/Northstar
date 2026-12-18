"""Model providers behind ``AgentRuntime``: Anthropic (the reference), OpenAI and Google Gemini.

Each user brings their own key for one provider (``app.services.user_keys``). The runtime speaks the Anthropic
Messages shape; the OpenAI and Gemini clients here accept the same request (``client.messages.stream(...)``),
translate it to their own SDK, and hand back Anthropic-shaped text events, content blocks (``text`` and
``tool_use``), stop reasons and token usage. So the tool loop, the SSE events, the trace and the spend ledger
are the same for every provider. Features with no equivalent degrade cleanly: prompt caching hints, adaptive
thinking, effort and server-side refusal fallbacks are Anthropic-only and are dropped for the others.

Called by: app.agents.llm (client_for_user, validate_key), app.agents.pricing (prices),
    app.api.account_keys (the catalogue for the Settings page).
"""

from __future__ import annotations

from app.agents.providers.catalog import (
    PROVIDERS,
    ModelOption,
    Provider,
    model_price,
    provider_for_model,
    public_catalog,
)
from app.agents.providers.common import ProviderAPIError

__all__ = [
    "PROVIDERS",
    "ModelOption",
    "Provider",
    "ProviderAPIError",
    "model_price",
    "provider_for_model",
    "public_catalog",
]
