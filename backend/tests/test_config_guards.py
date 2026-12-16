"""Values that come from config instead of literals."""

from app.config import get_settings
from app.models import AgentConfig


def test_agent_config_model_defaults_to_the_configured_model(monkeypatch):
    monkeypatch.setattr(get_settings(), "default_model", "claude-haiku-5-5")
    assert AgentConfig(key="x", name="X", system_prompt="p").model == "claude-haiku-5-5"
