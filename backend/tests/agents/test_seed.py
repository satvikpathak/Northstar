import pytest
import yaml

from app.agents.pricing import ALLOWED_MODELS
from app.agents.seed import AGENT_KEYS, EFFORTS, ensure_agent_configs, load_seed_agents, reset_agent
from app.agents.tools.registry import all_tools
from app.models import AgentConfig, Role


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


@pytest.fixture
def seed_copy(tmp_path, monkeypatch):
    """Point the seed loader at an editable copy of agents.yaml; restore the real file after."""
    from app.agents import seed as seed_module

    path = tmp_path / "agents.yaml"
    path.write_text(seed_module.SEED_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(seed_module, "SEED_PATH", path)
    seed_module.reload_seed_agents()  # start every test from a fresh read, whatever ran before
    yield path
    monkeypatch.undo()
    seed_module.reload_seed_agents()


def test_reset_rereads_an_edited_agents_yaml_without_a_restart(session, seed_copy):
    ensure_agent_configs(session)
    assert load_seed_agents()["planner"]["max_steps"] == 10  # the in-memory read
    edited = yaml.safe_load(seed_copy.read_text(encoding="utf-8"))
    edited["planner"]["max_steps"] = 7
    seed_copy.write_text(yaml.safe_dump(edited, sort_keys=False), encoding="utf-8")

    restored = reset_agent(session, "planner")
    assert restored.max_steps == 7
    assert load_seed_agents()["planner"]["max_steps"] == 7  # everyone else sees the new file too


def test_reset_with_a_broken_agents_yaml_changes_nothing(session, seed_copy):
    ensure_agent_configs(session)
    cfg = session.get(AgentConfig, "planner")
    cfg.effort = "low"
    session.add(cfg)
    session.commit()
    before = load_seed_agents()
    seed_copy.write_text("mentor: {}\n", encoding="utf-8")  # wrong agent set

    with pytest.raises(ValueError):
        reset_agent(session, "planner")
    session.refresh(cfg)
    assert cfg.effort == "low"  # the row was not touched
    assert load_seed_agents() is before  # the last good read is still served


def test_reset_route_reports_an_invalid_agents_yaml(client, session, seed_copy):
    from .conftest import auth, make_user

    admin = make_user(session, "admin-reset@example.edu", Role.admin)
    ensure_agent_configs(session)
    edited = yaml.safe_load(seed_copy.read_text(encoding="utf-8"))
    edited["planner"]["model"] = "gpt-4o"
    seed_copy.write_text(yaml.safe_dump(edited, sort_keys=False), encoding="utf-8")

    bad = client.post("/api/admin/agents/planner/reset", headers=auth(admin))
    assert bad.status_code == 422
    assert "agents.yaml is invalid, so nothing was reset" in bad.json()["detail"]
    assert "planner: model must be one of" in bad.json()["detail"]
    # the last good file is still served
    assert client.get("/api/admin/agents", headers=auth(admin)).status_code == 200

    edited["planner"]["model"] = "claude-sonnet-5-5"
    seed_copy.write_text(yaml.safe_dump(edited, sort_keys=False), encoding="utf-8")
    ok = client.post("/api/admin/agents/planner/reset", headers=auth(admin))
    assert ok.status_code == 200 and ok.json()["model"] == "claude-sonnet-5-5"


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("system_prompt", 123, "planner: system_prompt must be non-blank text"),
        ("system_prompt", "x" * 30_001, "planner: system_prompt is longer than 30000 characters"),
        ("name", None, "planner: name must be non-blank text"),
        ("tools", [{"a": 1}], "planner: tools must be a list of tool names"),
        ("tools", ["get_project_state", "get_project_state"], "planner: tools must be known tool names"),
        ("enabled", "no thanks", "planner: enabled must be true or false"),
        ("max_steps", True, "planner: max_steps must be a whole number"),
        ("effort", "extreme", "planner: effort must be one of"),
    ],
)
def test_reset_rejects_wrongly_typed_values_and_keeps_the_last_good_read(
    session, seed_copy, field, value, message
):
    ensure_agent_configs(session)
    before = load_seed_agents()
    edited = yaml.safe_load(seed_copy.read_text(encoding="utf-8"))
    edited["planner"][field] = value
    seed_copy.write_text(yaml.safe_dump(edited, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        reset_agent(session, "planner")
    assert load_seed_agents() is before
    assert session.get(AgentConfig, "planner").system_prompt == before["planner"]["system_prompt"].strip()


def test_reset_route_reports_a_yaml_syntax_error_and_a_missing_file(client, session, seed_copy):
    from .conftest import auth, make_user

    admin = make_user(session, "admin-syntax@example.edu", Role.admin)
    ensure_agent_configs(session)
    seed_copy.write_text("mentor:\n  name: [unclosed\n", encoding="utf-8")
    bad = client.post("/api/admin/agents/mentor/reset", headers=auth(admin))
    assert bad.status_code == 422 and "agents.yaml is invalid, so nothing was reset" in bad.json()["detail"]

    seed_copy.unlink()  # e.g. an editor's save that replaces the file
    gone = client.post("/api/admin/agents/mentor/reset", headers=auth(admin))
    assert gone.status_code == 422
    assert client.get("/api/admin/agents", headers=auth(admin)).status_code == 200
