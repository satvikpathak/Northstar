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
                "(1, 'failed', NULL), (2, 'done', 'An answer.'), (3, 'done', ''), (4, 'refused', NULL), "
                "(5, 'failed', 'A partial answer.')"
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
                "('assistant', 'z', 4), ('user', 'question', 1), ('assistant', 'no run', NULL), "
                "('assistant', 'A partial answer.', 5)"
            )
        )
    upgrade_agent_tables(engine)
    with engine.connect() as conn:
        flags = [
            bool(v) for v in conn.execute(text("SELECT synthetic FROM chatmessage ORDER BY id")).scalars()
        ]
    # A failed run that kept a partial answer stored the model's own text: not a server notice.
    assert flags == [True, False, True, True, False, False, False]


def test_old_notices_are_marked_on_a_database_that_already_has_the_column():
    # A database upgraded by an earlier build has the column (all false) and its old notices unmarked.
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE chatmessage "
                "(id INTEGER PRIMARY KEY, role VARCHAR, content TEXT, synthetic BOOLEAN NOT NULL DEFAULT 0)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO chatmessage (role, content) VALUES "
                "('assistant', 'Sorry, I could not answer this time (x). Please try again.'), "
                "('assistant', 'A real answer.')"
            )
        )
    assert upgrade_agent_tables(engine) == []  # no column to add
    with engine.connect() as conn:
        flags = [
            bool(v) for v in conn.execute(text("SELECT synthetic FROM chatmessage ORDER BY id")).scalars()
        ]
    assert flags == [True, False]
    upgrade_agent_tables(engine)  # every start: idempotent
    with engine.connect() as conn:
        flags = [
            bool(v) for v in conn.execute(text("SELECT synthetic FROM chatmessage ORDER BY id")).scalars()
        ]
    assert flags == [True, False]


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


def test_adds_the_ledger_own_key_flag_to_an_existing_ledger():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE model_call_ledger (id INTEGER PRIMARY KEY, actual_usd FLOAT)"))
        conn.execute(text("INSERT INTO model_call_ledger (actual_usd) VALUES (1.5)"))
    assert upgrade_agent_tables(engine) == ["model_call_ledger.own_key"]
    assert upgrade_agent_tables(engine) == []
    with engine.connect() as conn:  # spend from before the flag was server-paid: it stays in the global total
        assert not conn.execute(text("SELECT own_key FROM model_call_ledger")).scalar_one()
