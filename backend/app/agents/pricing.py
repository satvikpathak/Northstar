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


def cost_usd(model: str, usage: TokenUsage) -> float:
    """Cost of ``usage`` on ``model`` in USD. Unknown models cost 0 and log a warning."""
    price = PRICES.get(model)
    if price is None:
        log.warning("No price known for model %r; recording cost 0", model)
        return 0.0
    total = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_input_tokens * price.cache_read
        + usage.cache_creation_input_tokens * price.cache_write
    ) / 1_000_000
    return round(total, 6)
