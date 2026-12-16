"""The scripted Anthropic stand-in lives in ``app.agents.fake_llm`` (also used by ``LLM_FAKE=1``).

``client.messages.stream`` and ``client.beta.messages.stream`` share one script and one ``calls`` list;
``paths`` records which of the two each call used ("messages" or "beta").
"""

from app.agents.fake_llm import (
    FakeAnthropic,
    FakeBetaMessages,
    FakeMessages,
    FakeStream,
    fallback,
    iteration,
    text,
    thinking,
    tool_use,
    turn,
)

__all__ = [
    "FakeAnthropic",
    "FakeBetaMessages",
    "FakeMessages",
    "FakeStream",
    "fallback",
    "iteration",
    "text",
    "thinking",
    "tool_use",
    "turn",
]
