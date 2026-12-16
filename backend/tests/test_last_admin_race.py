"""Two admins deleting themselves at the same moment must not leave the site with no admin.

Needs a real Postgres (row locks): set TEST_POSTGRES_URL (an empty database).
"""

import os
import threading

import pytest
from fastapi import HTTPException
from sqlalchemy import delete
from sqlmodel import Session, SQLModel

from app.models import Role, User

PG = os.environ.get("TEST_POSTGRES_URL")


@pytest.mark.skipif(not PG, reason="needs TEST_POSTGRES_URL (an empty Postgres database)")
def test_two_admins_deleting_at_once_leave_one():
    from app import db
    from app.api.account import refuse_last_admin

    engine = db._make_engine(PG)
    SQLModel.metadata.create_all(engine, tables=[User.__table__])
    with Session(engine) as s:
        s.exec(delete(User))
        a = User(email="a@x.edu", name="A", role=Role.admin, password_hash="x")
        b = User(email="b@x.edu", name="B", role=Role.admin, password_hash="x")
        s.add_all([a, b])
        s.commit()
        ids = a.id, b.id

    first = Session(engine)
    refuse_last_admin(first)  # two admins: allowed; holds the admin rows until commit
    first.delete(first.get(User, ids[0]))
    first.flush()

    outcome: list[str] = []

    def second() -> None:
        with Session(engine) as s:
            try:
                refuse_last_admin(s)  # must wait for the first transaction, then see one admin
                s.delete(s.get(User, ids[1]))
                s.commit()
                outcome.append("deleted")
            except HTTPException as exc:
                outcome.append(str(exc.status_code))

    t = threading.Thread(target=second)
    t.start()
    t.join(1.0)
    assert t.is_alive(), "the second deletion must wait for the first"
    first.commit()
    first.close()
    t.join(10)
    assert outcome == ["409"]
    with Session(engine) as s:
        assert s.get(User, ids[1]) is not None
        s.exec(delete(User))
        s.commit()
    engine.dispose()
