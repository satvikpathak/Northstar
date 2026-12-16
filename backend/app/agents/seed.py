"""Seed and reset agent configurations from ``seeds/agents.yaml``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.models import AgentConfig, utcnow

SEED_PATH = Path(__file__).parent / "seeds" / "agents.yaml"
AGENT_KEYS = ("mentor", "scope", "datasets", "planner", "reviewer")
EFFORTS = ("low", "medium", "high", "xhigh", "max")


@lru_cache
def load_seed_agents() -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(SEED_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != set(AGENT_KEYS):
        raise ValueError(f"{SEED_PATH} must define exactly the agents {AGENT_KEYS}")
    return data


def _apply(config: AgentConfig, seed: dict[str, Any]) -> AgentConfig:
    config.name = seed["name"]
    config.description = seed.get("description", "")
    config.system_prompt = seed["system_prompt"].strip()
    config.model = seed["model"]
    config.effort = seed["effort"]
    config.tools = list(seed["tools"])
    config.max_steps = int(seed["max_steps"])
    config.enabled = bool(seed.get("enabled", True))
    config.updated_at = utcnow()
    return config


def ensure_agent_configs(session: Session) -> list[str]:
    """Insert any agent config that is missing. Existing (possibly edited) rows are left alone."""
    inserted = []
    for key, seed in load_seed_agents().items():
        if session.get(AgentConfig, key) is None:
            session.add(_apply(AgentConfig(key=key, name=seed["name"], system_prompt=""), seed))
            inserted.append(key)
    if inserted:
        try:
            session.commit()
        except IntegrityError:  # another process seeded the same rows at the same moment
            session.rollback()
            return []
    return inserted


def reset_agent(session: Session, key: str) -> AgentConfig:
    """Restore one agent to its seed values. Raises KeyError for an unknown key."""
    seed = load_seed_agents()[key]
    config = session.get(AgentConfig, key) or AgentConfig(key=key, name=seed["name"], system_prompt="")
    _apply(config, seed)
    session.add(config)
    session.commit()
    session.refresh(config)
    return config
