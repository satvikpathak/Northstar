import pytest

from app.agents.pricing import ALLOWED_MODELS
from app.agents.seed import AGENT_KEYS, EFFORTS, ensure_agent_configs, load_seed_agents, reset_agent
from app.agents.tools.registry import all_tools
from app.models import AgentConfig


def test_seed_file_is_valid():
    seeds = load_seed_agents()
    tools = all_tools()
    assert tuple(seeds) == AGENT_KEYS
    for key, seed in seeds.items():
        assert seed["model"] in ALLOWED_MODELS, key
        assert seed["effort"] in EFFORTS, key
        assert set(seed["tools"]) <= set(tools), key
        assert 1 <= seed["max_steps"] <= 50
        assert len(seed["system_prompt"]) > 800, key
    assert seeds["mentor"]["effort"] == "medium"
    assert all(seeds[k]["effort"] == "high" for k in AGENT_KEYS if k != "mentor")
    assert seeds["mentor"]["tools"] == ["get_project_state", "delegate"]
    # only the mentor may delegate, and every tool is used by some agent
    assert [k for k in AGENT_KEYS if "delegate" in seeds[k]["tools"]] == ["mentor"]
    assert set().union(*(set(s["tools"]) for s in seeds.values())) == set(tools)
    # the planner and scope agents can only propose; they never get direct write tools
    assert "propose_plan" in seeds["planner"]["tools"] and "propose_scope" in seeds["scope"]["tools"]


def test_ensure_is_idempotent_and_keeps_edits(session):
    assert ensure_agent_configs(session) == list(AGENT_KEYS)
    mentor = session.get(AgentConfig, "mentor")
    mentor.system_prompt = "edited live"
    session.add(mentor)
    session.commit()
    assert ensure_agent_configs(session) == []
    session.refresh(mentor)
    assert mentor.system_prompt == "edited live"


def test_reset_agent_restores_seed(session):
    ensure_agent_configs(session)
    cfg = session.get(AgentConfig, "planner")
    cfg.effort, cfg.tools, cfg.max_steps = "low", ["get_project_state"], 2
    session.add(cfg)
    session.commit()
    restored = reset_agent(session, "planner")
    assert restored.effort == "high" and "schedule_milestones" in restored.tools and restored.max_steps == 10
    with pytest.raises(KeyError):
        reset_agent(session, "ghost")
