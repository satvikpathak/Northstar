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


def test_adds_the_chat_message_synthetic_marker():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE chatmessage (id INTEGER PRIMARY KEY, role VARCHAR, content TEXT)"))
        conn.execute(text("INSERT INTO chatmessage (role, content) VALUES ('assistant', 'old reply')"))
    assert upgrade_agent_tables(engine) == ["chatmessage.synthetic"]
    assert upgrade_agent_tables(engine) == []
    with engine.connect() as conn:
        assert not conn.execute(text("SELECT synthetic FROM chatmessage")).scalar_one()


def test_old_server_notices_are_marked_synthetic_when_the_column_is_added():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE chatmessage (id INTEGER PRIMARY KEY, role VARCHAR, content TEXT)"))
        conn.execute(
            text(
                "INSERT INTO chatmessage (role, content) VALUES "
                "('user', 'Sorry, I could not answer this time (x). Please try again.'), "
                "('assistant', 'Sorry, I could not answer this time (the run failed). Please try again.'), "
                "('assistant', 'A real answer.')"
            )
        )
    upgrade_agent_tables(engine)
    with engine.connect() as conn:
        flags = [
            bool(v) for v in conn.execute(text("SELECT synthetic FROM chatmessage ORDER BY id")).scalars()
        ]
    assert flags == [False, True, False]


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
