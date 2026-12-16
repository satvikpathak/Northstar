"""A database seeded before an agents.yaml change must get the new defaults on startup, unless the agent
was customised on the Admin page (then it is left alone; Admin "Reset to default" applies them)."""

import logging
from pathlib import Path

import yaml
from sqlmodel import select

from app.agents.seed import _apply, ensure_agent_configs, load_seed_agents
from app.models import AgentConfig

# agents.yaml as released on main (commit ed627a7), before the reviewer got find_evidence.
OLD = yaml.safe_load(
    (Path(__file__).parent / "seed_fixtures" / "agents_main_ed627a7.yaml").read_text(encoding="utf-8")
)


def _seed_old(session) -> None:
    for key, seed in OLD.items():
        session.add(_apply(AgentConfig(key=key, name=seed["name"], system_prompt=""), seed))
    session.commit()


def test_unedited_old_defaults_are_upgraded(session):
    _seed_old(session)
    ensure_agent_configs(session)
    reviewer = session.get(AgentConfig, "reviewer")
    session.refresh(reviewer)
    assert "find_evidence" in reviewer.tools
    assert reviewer.system_prompt == load_seed_agents()["reviewer"]["system_prompt"].strip()


def test_customised_agents_are_left_alone_and_logged(session, caplog):
    _seed_old(session)
    reviewer = session.get(AgentConfig, "reviewer")
    reviewer.system_prompt += "\nAlways answer in French."
    session.add(reviewer)
    session.commit()
    with caplog.at_level(logging.WARNING):
        ensure_agent_configs(session)
    session.refresh(reviewer)
    assert "find_evidence" not in reviewer.tools and reviewer.system_prompt.endswith("French.")
    assert "reviewer" in caplog.text and "Reset to default" in caplog.text


def test_model_and_effort_choices_survive_the_upgrade(session):
    _seed_old(session)
    reviewer = session.get(AgentConfig, "reviewer")
    reviewer.model, reviewer.effort = "claude-haiku-5-5", "low"
    session.add(reviewer)
    session.commit()
    ensure_agent_configs(session)
    session.refresh(reviewer)
    assert "find_evidence" in reviewer.tools and (reviewer.model, reviewer.effort) == (
        "claude-haiku-5-5",
        "low",
    )


def test_current_defaults_are_not_touched(session):
    ensure_agent_configs(session)
    before = {c.key: c.updated_at for c in session.exec(select(AgentConfig))}
    ensure_agent_configs(session)
    assert {c.key: c.updated_at for c in session.exec(select(AgentConfig))} == before


def test_main_2d9a6aa_defaults_get_classify_project(session):
    """A database seeded with main 2d9a6aa (ML layer, before the trained models) gets classify_project."""
    old = yaml.safe_load(
        (Path(__file__).parent / "seed_fixtures" / "agents_main_2d9a6aa.yaml").read_text(encoding="utf-8")
    )
    for key, seed in old.items():
        session.add(_apply(AgentConfig(key=key, name=seed["name"], system_prompt=""), seed))
    session.commit()
    ensure_agent_configs(session)
    for key in ("scope", "datasets"):
        config = session.get(AgentConfig, key)
        session.refresh(config)
        assert "classify_project" in config.tools
        assert config.system_prompt == load_seed_agents()[key]["system_prompt"].strip()
    reviewer = session.get(AgentConfig, "reviewer")
    assert "find_evidence" in reviewer.tools


def test_every_seeded_tool_is_registered():
    from app.agents.tools.registry import all_tools

    names = set(all_tools())
    for key, seed in load_seed_agents().items():
        assert set(seed["tools"]) <= names, key


def test_main_b8dfa6b_mentor_gets_the_new_wording(session):
    """A database seeded with main b8dfa6b (before the Northstar UI) gets the mentor default it now ships."""
    old = yaml.safe_load(
        (Path(__file__).parent / "seed_fixtures" / "agents_main_b8dfa6b.yaml").read_text(encoding="utf-8")
    )
    for key, seed in old.items():
        session.add(_apply(AgentConfig(key=key, name=seed["name"], system_prompt=""), seed))
    session.commit()
    ensure_agent_configs(session)
    mentor = session.get(AgentConfig, "mentor")
    session.refresh(mentor)
    assert mentor.system_prompt == load_seed_agents()["mentor"]["system_prompt"].strip()
