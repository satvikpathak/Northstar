import pytest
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


def test_notices_attached_to_runs_without_an_answer_are_marked_synthetic():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE agentrun (id INTEGER PRIMARY KEY, status VARCHAR, final_text TEXT)"))
        conn.execute(
            text(
                "INSERT INTO agentrun (id, status, final_text) VALUES "
                "(1, 'failed', NULL), (2, 'done', 'An answer.'), (3, 'done', ''), (4, 'refused', NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE chatmessage "
                "(id INTEGER PRIMARY KEY, role VARCHAR, content TEXT, run_id INTEGER)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO chatmessage (role, content, run_id) VALUES "
                "('assistant', 'x', 1), ('assistant', 'An answer.', 2), ('assistant', 'y', 3), "
                "('assistant', 'z', 4), ('user', 'question', 1), ('assistant', 'no run', NULL)"
            )
        )
    upgrade_agent_tables(engine)
    with engine.connect() as conn:
        flags = [
            bool(v) for v in conn.execute(text("SELECT synthetic FROM chatmessage ORDER BY id")).scalars()
        ]
    assert flags == [True, False, True, True, False, False]


def test_the_column_is_not_added_without_its_notice_marking(tmp_path, monkeypatch):
    # The column and the marking commit together: a failure in between leaves neither, so the next start
    # adds the column and marks the old notices then.
    from app.agents import schema

    engine = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE chatmessage (id INTEGER PRIMARY KEY, role VARCHAR, content TEXT)"))

    def boom(*args, **kwargs):
        raise RuntimeError("crash between the column and the marking")

    monkeypatch.setattr(schema, "_mark_old_notices", boom)
    with pytest.raises(RuntimeError):
        upgrade_agent_tables(engine)
    with engine.connect() as conn:
        names = [r[1] for r in conn.execute(text("PRAGMA table_info(chatmessage)"))]
    assert "synthetic" not in names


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
