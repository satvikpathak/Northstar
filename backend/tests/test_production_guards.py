"""A production deploy refuses to start with development defaults."""

import pytest

from app.config import Settings, production_problems

GOOD = {
    "environment": "production",
    "jwt_secret": "j" * 40,
    "edge_secret": "e" * 40,
    "seed_demo": False,
    "database_url": "postgresql://u:p@ep-x-pooler.ap-southeast-1.aws.neon.tech/db?sslmode=require",
    "max_daily_cost_usd_global": 3.0,
    "ml_encoder": "fastembed",
}


def make(**overrides) -> Settings:
    return Settings(_env_file=None, **(GOOD | overrides))


def test_good_production_config_passes(monkeypatch):
    monkeypatch.delenv("LLM_FAKE", raising=False)
    assert production_problems(make(), env={}) == []


@pytest.mark.parametrize(
    ("override", "needle"),
    [
        ({"jwt_secret": "change-me-in-production"}, "JWT_SECRET"),
        ({"jwt_secret": "short"}, "JWT_SECRET"),
        ({"seed_demo": True}, "SEED_DEMO"),
        ({"database_url": "sqlite:///./data/projectpilot.db"}, "DATABASE_URL"),
        ({"database_url": "postgresql://u:p@db.example.com/db"}, "sslmode"),
        ({"database_url": "postgresql://u:p@db.example.com/db?sslmode=disable"}, "sslmode"),
        ({"edge_secret": ""}, "EDGE_SECRET"),
        ({"edge_secret": "short"}, "EDGE_SECRET"),
        ({"max_daily_cost_usd_global": 0}, "MAX_DAILY_COST_USD_GLOBAL"),
        ({"ml_encoder": "hash"}, "ML_ENCODER"),
        ({"ml_encoder": " HASH "}, "ML_ENCODER"),
        ({"key_encryption_secret": "short"}, "KEY_ENCRYPTION_SECRET"),
    ],
)
def test_each_unsafe_value_is_named(override, needle):
    problems = production_problems(make(**override), env={})
    assert any(needle in p for p in problems), problems


def test_llm_fake_is_refused():
    assert any("LLM_FAKE" in p for p in production_problems(make(), env={"LLM_FAKE": "1"}))


def test_problems_never_contain_secret_values():
    secret = "sup3r-s3cret-value"
    text = " ".join(production_problems(make(jwt_secret=secret, edge_secret=secret), env={}))
    assert secret not in text


def test_render_without_production_environment_is_refused():
    """Render sets RENDER=true: a deploy that forgot ENVIRONMENT=production must not serve."""
    dev = Settings(_env_file=None, environment="development")
    assert any("ENVIRONMENT" in p for p in production_problems(dev, env={"RENDER": "true"}))
    assert production_problems(dev, env={}) == []


def test_lifespan_refuses_to_boot(monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import app

    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(RuntimeError, match="Refusing to start"):
        with TestClient(app):
            pass


def test_render_blueprint_sets_a_global_spend_cap():
    """render.yaml sets MAX_DAILY_COST_USD_GLOBAL, which the spend ledger reads before each model call."""
    import re
    from pathlib import Path

    blueprint = Path(__file__).resolve().parents[2] / "render.yaml"
    if not blueprint.exists():  # the backend alone (e.g. inside the API image)
        pytest.skip("render.yaml is not in this checkout")
    match = re.search(r"key: MAX_DAILY_COST_USD_GLOBAL, value: \"([0-9.]+)\"", blueprint.read_text())
    assert match and float(match.group(1)) > 0
    assert "max_daily_cost_usd_global" in Settings.model_fields


def test_no_encryption_secret_is_allowed_it_only_means_demo_mode(monkeypatch):
    monkeypatch.delenv("LLM_FAKE", raising=False)
    assert production_problems(make(key_encryption_secret=None), env={}) == []
    assert production_problems(make(key_encryption_secret="k" * 40), env={}) == []
