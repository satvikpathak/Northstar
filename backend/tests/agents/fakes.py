"""The scripted Anthropic stand-in lives in ``app.agents.fake_llm`` (also used by ``LLM_FAKE=1``)."""

from app.agents.fake_llm import FakeAnthropic, FakeMessages, FakeStream, text, thinking, tool_use, turn

__all__ = ["FakeAnthropic", "FakeMessages", "FakeStream", "text", "thinking", "tool_use", "turn"]
