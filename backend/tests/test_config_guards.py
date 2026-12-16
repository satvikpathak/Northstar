"""Configuration that must never reach production, and values that come from config instead of literals."""

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.models import AgentConfig


def test_hash_encoder_is_refused_in_production():
    with pytest.raises(ValidationError, match="ML_ENCODER=hash"):
        Settings(environment="production", ml_encoder="hash")
    with pytest.raises(ValidationError, match="ML_ENCODER=hash"):
        Settings(environment="prod", ml_encoder=" HASH ")


def test_hash_encoder_is_allowed_outside_production_and_the_model_in_production():
    assert Settings(environment="test", ml_encoder="hash").ml_encoder == "hash"
    assert Settings(environment="production", ml_encoder="fastembed").ml_encoder == "fastembed"


def test_agent_config_model_defaults_to_the_configured_model(monkeypatch):
    monkeypatch.setattr(get_settings(), "default_model", "claude-haiku-5-5")
    assert AgentConfig(key="x", name="X", system_prompt="p").model == "claude-haiku-5-5"
