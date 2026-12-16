"""Seed and reset agent configurations from ``seeds/agents.yaml``."""

from __future__ import annotations

import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.models import AgentConfig, utcnow

SEED_PATH = Path(__file__).parent / "seeds" / "agents.yaml"
PREVIOUS_DEFAULTS_PATH = Path(__file__).parent / "seeds" / "previous_defaults.yaml"
log = logging.getLogger(__name__)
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


def default_hash(system_prompt: str, tools: list[str]) -> str:
    """Fingerprint of an agent's prompt and tools, to tell an unedited old default from a customised one."""
    payload = {"system_prompt": system_prompt.strip(), "tools": list(tools)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


@lru_cache
def previous_default_hashes() -> dict[str, frozenset[str]]:
    data = yaml.safe_load(PREVIOUS_DEFAULTS_PATH.read_text(encoding="utf-8")) or {}
    return {key: frozenset(hashes or []) for key, hashes in data.items()}


def upgrade_agent_defaults(session: Session) -> list[str]:
    """Bring unedited agents up to the current defaults (prompt and tools). Customised ones are left alone.

    Returns the keys that were upgraded. The caller commits.
    """
    upgraded = []
    previous = previous_default_hashes()
    for key, seed in load_seed_agents().items():
        config = session.get(AgentConfig, key)
        if config is None:
            continue
        current = default_hash(seed["system_prompt"], seed["tools"])
        stored = default_hash(config.system_prompt, config.tools)
        if stored == current:
            continue
        if stored in previous.get(key, frozenset()):
            config.system_prompt = seed["system_prompt"].strip()
            config.tools = list(seed["tools"])
            config.updated_at = utcnow()
            session.add(config)
            upgraded.append(key)
            log.info("Agent %s upgraded to the new default prompt and tools", key)
        else:
            log.warning(
                "Agent %s was customised, so the new default prompt and tools were not applied; "
                "use Admin > Agents > Reset to default to apply them",
                key,
            )
    return upgraded


def ensure_agent_configs(session: Session) -> list[str]:
    """Insert any agent config that is missing and upgrade unedited old defaults (``upgrade_agent_defaults``).
    Customised rows are left alone. Returns the inserted keys."""
    inserted = []
    for key, seed in load_seed_agents().items():
        if session.get(AgentConfig, key) is None:
            session.add(_apply(AgentConfig(key=key, name=seed["name"], system_prompt=""), seed))
            inserted.append(key)
    upgraded = upgrade_agent_defaults(session)
    if inserted or upgraded:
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
