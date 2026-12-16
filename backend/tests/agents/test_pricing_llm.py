import logging

import anthropic
import httpx
import pytest

from app.agents import llm
from app.agents.pricing import ALLOWED_MODELS, PRICES, TokenUsage, cost_usd


def test_price_table_matches_published_rates():
    assert PRICES["claude-opus-5-5"].input == 4.0
    assert PRICES["claude-opus-5-5"].output == 20.0
    assert PRICES["claude-opus-5-5"].cache_read == 0.20
    assert PRICES["claude-opus-5-5"].cache_write == pytest.approx(5.0)
    assert PRICES["claude-sonnet-5-5"].cache_read == 0.10
    assert PRICES["claude-haiku-5-5"].output == 0.50
    assert set(ALLOWED_MODELS) == {"claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"}


def test_cost_counts_all_four_token_kinds():
    usage = TokenUsage(
        input_tokens=1_000_000,
        output_tokens=100_000,
        cache_read_input_tokens=2_000_000,
        cache_creation_input_tokens=400_000,
    )
    # 4.00 + 2.00 + 0.40 + 0.4 * 5.00
    assert cost_usd("claude-opus-5-5", usage) == pytest.approx(8.40)


def test_unknown_model_costs_zero_with_warning(caplog):
    with caplog.at_level(logging.WARNING):
        assert cost_usd("gpt-imaginary", TokenUsage(input_tokens=10)) == 0.0
    assert "No price known" in caplog.text


def test_usage_add_tolerates_missing_and_none_fields():
    class U:
        input_tokens = 10
        output_tokens = 5
        cache_read_input_tokens = None

    total = TokenUsage()
    total.add(U())
    total.add(U())
    total.add(None)
    assert (total.input_tokens, total.output_tokens, total.cache_read_input_tokens) == (20, 10, 0)


def test_missing_api_key_fails_fast(monkeypatch):
    llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", None)
    assert llm.llm_configured() is False
    with pytest.raises(llm.LLMNotConfiguredError, match="ANTHROPIC_API_KEY is not set"):
        llm.get_client()


def test_factory_override_and_real_client(monkeypatch):
    sentinel = object()
    llm.set_client_factory(lambda: sentinel)
    try:
        assert llm.llm_configured() is True
        assert llm.get_client() is sentinel
    finally:
        llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", "sk-test")
    client = llm.get_client()
    assert isinstance(client, anthropic.AsyncAnthropic)
    assert llm.get_client() is client  # reused


def _status_error(cls, status):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    resp = httpx.Response(status, request=req, json={"error": {"message": "boom"}})
    return cls("boom", response=resp, body=None)


def test_describe_api_error_is_specific():
    assert "authentication" in llm.describe_api_error(_status_error(anthropic.AuthenticationError, 401))
    assert "rate limiting" in llm.describe_api_error(_status_error(anthropic.RateLimitError, 429))
    assert "HTTP 500" in llm.describe_api_error(_status_error(anthropic.InternalServerError, 500))
    conn = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
    assert "Could not reach" in llm.describe_api_error(conn)


def test_unknown_fallback_model_is_priced_like_the_requested_model(caplog):
    from types import SimpleNamespace

    from app.agents.pricing import call_usage

    def entry(kind, model, i, o):
        return SimpleNamespace(
            type=kind,
            model=model,
            input_tokens=i,
            output_tokens=o,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        )

    usage = SimpleNamespace(
        iterations=[
            entry("message", "claude-opus-5-5", 1000, 0),
            entry("fallback_message", "claude-future-9", 1000, 100),
        ]
    )
    with caplog.at_level(logging.WARNING):
        tokens, cost = call_usage("claude-opus-5-5", usage)
    assert (tokens.input_tokens, tokens.output_tokens) == (2000, 100)
    # Never $0: a fallback model without a listed price is costed at the requested model's price.
    assert cost == pytest.approx((2000 * 4.0 + 100 * 20.0) / 1_000_000)
    assert any("claude-future-9" in r.getMessage() for r in caplog.records)
