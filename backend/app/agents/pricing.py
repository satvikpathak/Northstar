"""Model price table and token-cost arithmetic.

Prices are USD per 1M tokens. Cache writes cost 1.25x the input price. This module is the single source of
truth for which models the Admin page may select (``ALLOWED_MODELS``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

CACHE_WRITE_MULTIPLIER = 1.25


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float

    @property
    def cache_write(self) -> float:
        return self.input * CACHE_WRITE_MULTIPLIER


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(input=4.00, output=20.00, cache_read=0.20),
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_read=0.10),
    # Haiku cache reads are not listed separately; the standard 0.1x of input applies.
    "claude-haiku-5-5": Price(input=0.10, output=0.50, cache_read=0.01),
}

ALLOWED_MODELS: tuple[str, ...] = tuple(PRICES)

# Models that server-side refusal fallback can route to. They cannot be picked on the Admin page; they are
# priced so that a turn a fallback model served is still costed. Cache reads at the standard 0.1x of input.
FALLBACK_PRICES: dict[str, Price] = {
    "claude-opus-5": Price(input=5.00, output=25.00, cache_read=0.50),
    "claude-opus-4-8": Price(input=5.00, output=25.00, cache_read=0.50),
    "claude-sonnet-5": Price(input=2.00, output=10.00, cache_read=0.20),
}


@dataclass
class TokenUsage:
    """Running token totals for one agent run (or one model call)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    def add(self, usage: Any) -> None:
        """Add an SDK ``Usage`` object (or a lookalike). Missing or None fields count as 0."""
        if usage is None:
            return
        self.input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
        self.output_tokens += int(getattr(usage, "output_tokens", 0) or 0)
        self.cache_read_input_tokens += int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        self.cache_creation_input_tokens += int(getattr(usage, "cache_creation_input_tokens", 0) or 0)


def _provider_price(model: str) -> Price | None:
    """OpenAI and Gemini models a user may pick with their own key (app.agents.providers.catalog)."""
    from app.agents.providers.catalog import model_price  # imported here: the catalog imports this module

    return model_price(model)


def _raw_cost(model: str, usage: TokenUsage) -> float:
    price = PRICES.get(model) or FALLBACK_PRICES.get(model) or _provider_price(model)
    if price is None:
        log.warning("No price known for model %r; recording cost 0", model)
        return 0.0
    return (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_input_tokens * price.cache_read
        + usage.cache_creation_input_tokens * price.cache_write
    ) / 1_000_000


def cost_usd(model: str, usage: TokenUsage) -> float:
    """Cost of ``usage`` on ``model`` in USD. Unknown models cost 0 and log a warning."""
    return round(_raw_cost(model, usage), 6)


def call_usage(requested_model: str, usage: Any) -> tuple[TokenUsage, float]:
    """Tokens and unrounded USD cost of one model call.

    When a fallback model served the call, ``usage.iterations`` has one entry per attempt (the declined
    ones as ``message``, the serving one as ``fallback_message``) and the top-level fields cover only the
    serving attempt, so each attempt is counted at its own model's price. This counts a declined attempt
    even in refusal categories that are not billed before output, so it can overstate, never understate.
    """
    iterations = list(getattr(usage, "iterations", None) or [])
    if any(getattr(entry, "type", None) == "fallback_message" for entry in iterations):
        total = TokenUsage()
        cost = 0.0
        for entry in iterations:
            if getattr(entry, "type", None) not in ("message", "fallback_message"):
                continue
            part = TokenUsage()
            part.add(entry)
            total.add(entry)
            model = getattr(entry, "model", None) or requested_model
            if model not in PRICES and model not in FALLBACK_PRICES:
                # Default routing may pick a model this table does not list yet. Never cost it at $0
                # (that would hide spend from the daily budget): use the requested model's price.
                log.warning("No price known for fallback model %r; costing it as %r", model, requested_model)
                model = requested_model
            cost += _raw_cost(model, part)
        return total, cost
    part = TokenUsage()
    part.add(usage)
    return part, _raw_cost(requested_model, part)
