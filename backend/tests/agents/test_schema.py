from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from app.agents.schema import upgrade_agent_tables


def test_adds_missing_column_once_and_keeps_rows():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE agentrun (id INTEGER PRIMARY KEY, agent VARCHAR, cache_read_tokens INTEGER)")
        )
        conn.execute(text("INSERT INTO agentrun (agent, cache_read_tokens) VALUES ('mentor', 5)"))
    assert upgrade_agent_tables(engine) == ["agentrun.cache_write_tokens", "agentrun.user_id"]
    assert upgrade_agent_tables(engine) == []
    assert "cache_write_tokens" in {c["name"] for c in inspect(engine).get_columns("agentrun")}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT cache_write_tokens FROM agentrun")).scalar_one() == 0
        assert conn.execute(text("SELECT user_id FROM agentrun")).scalar_one() is None


def test_no_table_is_a_no_op():
    engine = create_engine("sqlite://")
    assert upgrade_agent_tables(engine) == []


def test_upgrade_indexes_agentrun_user_id():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE agentrun (id INTEGER PRIMARY KEY, agent VARCHAR)"))
    upgrade_agent_tables(engine)
    upgrade_agent_tables(engine)  # idempotent
    names = {ix["name"] for ix in inspect(engine).get_indexes("agentrun")}
    assert "ix_agentrun_user_id" in names
