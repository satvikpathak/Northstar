"""The providers and models a user may pick, with list prices and the steps to get a key.

Prices are USD per 1M tokens, standard (not batch) paid-tier list prices, read from the providers' own pricing
pages on 2026-12-18: platform.openai.com/docs/pricing (the "Short" rates, prompts up to 272k tokens) and
ai.google.dev/gemini-api/docs/pricing. Where a promotional price ends soon, the later (higher) price is used,
so the spend shown never understates. Anthropic prices come from ``app.agents.pricing.PRICES``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agents.pricing import PRICES, Price


@dataclass(frozen=True)
class ModelOption:
    id: str
    label: str
    price: Price
    note: str = ""


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    models: tuple[ModelOption, ...]
    default_model: str
    key_url: str
    steps: tuple[str, ...]
    key_hint: str
    degraded: tuple[str, ...] = field(default=())

    def model(self, model_id: str) -> ModelOption | None:
        return next((m for m in self.models if m.id == model_id), None)


ANTHROPIC = Provider(
    id="anthropic",
    name="Anthropic (Claude)",
    models=(
        ModelOption("claude-sonnet-5-5", "Claude Sonnet 5.5", PRICES["claude-sonnet-5-5"], "Recommended"),
        ModelOption("claude-opus-5-5", "Claude Opus 5.5", PRICES["claude-opus-5-5"], "Most capable"),
        ModelOption("claude-haiku-5-5", "Claude Haiku 5.5", PRICES["claude-haiku-5-5"], "Cheapest"),
    ),
    default_model="claude-sonnet-5-5",
    key_url="https://console.anthropic.com/settings/keys",
    steps=(
        "Go to console.anthropic.com and sign in or create an account.",
        "Open Settings, then API keys.",
        'Click "Create key", name it (for example Northstar) and copy it. It starts with sk-ant-.',
        "Add credit under Billing. API usage is billed separately from a Claude.ai subscription.",
    ),
    key_hint="sk-ant-...",
)

OPENAI = Provider(
    id="openai",
    name="OpenAI",
    models=(
        ModelOption(
            "gpt-6.1-terra", "GPT-6.1 Terra", Price(input=1.00, output=5.00, cache_read=0.05), "Recommended"
        ),
        ModelOption(
            "gpt-6.2-sol", "GPT-6.2 Sol", Price(input=2.00, output=10.00, cache_read=0.10), "More capable"
        ),
        ModelOption("gpt-6-luna", "GPT-6 Luna", Price(input=0.10, output=0.50, cache_read=0.01), "Cheapest"),
    ),
    default_model="gpt-6.1-terra",
    key_url="https://platform.openai.com/api-keys",
    steps=(
        "Go to platform.openai.com and sign in or create an account.",
        "Open the API keys page.",
        'Click "Create new secret key", name it (for example Northstar) and copy it. It starts with sk-.',
        "Add a payment method or credit under Billing. API usage is billed separately from ChatGPT.",
    ),
    key_hint="sk-...",
    degraded=(
        "Prompt caching hints and adaptive thinking are Claude features; OpenAI caches long prompts itself.",
    ),
)

GEMINI = Provider(
    id="gemini",
    name="Google Gemini",
    models=(
        ModelOption(
            "gemini-4-hydrogen",
            "Gemini 4 Hydrogen",
            Price(input=1.50, output=7.50, cache_read=0.075),
            "Recommended",
        ),
        # Promotional $0.75 / $3.75 / $0.075 until 2026-12-31; the price from 2027-01-01 is used.
        ModelOption("gemini-3.8-flash", "Gemini 3.8 Flash", Price(input=1.50, output=7.50, cache_read=0.15)),
        ModelOption(
            "gemini-3.5-flash-lite",
            "Gemini 3.5 Flash-Lite",
            Price(input=0.30, output=2.50, cache_read=0.03),
            "Cheapest",
        ),
    ),
    default_model="gemini-4-hydrogen",
    key_url="https://aistudio.google.com/apikey",
    steps=(
        "Go to aistudio.google.com and sign in with a Google account.",
        'Click "Get API key", then "Create API key" (in a new or an existing Google Cloud project).',
        "Copy the key.",
        "The free tier works with lower rate limits, and Google may use free-tier prompts to improve its "
        "products. "
        "Turn on billing in the project for higher limits.",
    ),
    key_hint="AI...",
    degraded=(
        "Prompt caching hints and adaptive thinking are Claude features; Gemini caches long prompts itself.",
    ),
)

PROVIDERS: dict[str, Provider] = {p.id: p for p in (ANTHROPIC, OPENAI, GEMINI)}


def provider_for_model(model: str) -> Provider | None:
    return next((p for p in PROVIDERS.values() if p.model(model) is not None), None)


def model_price(model: str) -> Price | None:
    """The list price of any model a user may pick (Anthropic, OpenAI or Gemini), or None."""
    for provider in PROVIDERS.values():
        option = provider.model(model)
        if option is not None:
            return option.price
    return None


def public_catalog() -> list[dict[str, Any]]:
    """What the Settings and welcome pages show: providers, models with prices, and the steps to get a key."""
    return [
        {
            "id": p.id,
            "name": p.name,
            "default_model": p.default_model,
            "key_url": p.key_url,
            "key_hint": p.key_hint,
            "steps": list(p.steps),
            "degraded": list(p.degraded),
            "models": [
                {
                    "id": m.id,
                    "label": m.label,
                    "note": m.note,
                    "input_per_mtok": m.price.input,
                    "output_per_mtok": m.price.output,
                }
                for m in p.models
            ],
        }
        for p in PROVIDERS.values()
    ]
