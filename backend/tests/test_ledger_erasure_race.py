"""A model call reserved while its user's account is being deleted must not keep the old user id.

Account deletion takes the spend ledger's lock before it unlinks the ledger rows, and a reservation records
the user only if the account still exists, read under that same lock. So the reservation either commits
first (and the deletion's unlink then nulls it) or waits for the deletion (and then sees no account).

Needs a real Postgres (advisory locks): set TEST_POSTGRES_URL (an empty database).
"""

import os
import threading

import pytest
from sqlalchemy import delete
from sqlmodel import Session, SQLModel, select

from app.models import ModelCallLedger, User

PG = os.environ.get("TEST_POSTGRES_URL")


@pytest.mark.skipif(not PG, reason="needs TEST_POSTGRES_URL (an empty Postgres database)")
def test_a_call_reserved_during_account_deletion_is_not_linked_to_the_deleted_user():
    from app import db
    from app.services import spend_ledger

    engine = db._make_engine(PG)
    SQLModel.metadata.create_all(engine, tables=[User.__table__, ModelCallLedger.__table__])
    with Session(engine) as s:
        s.exec(delete(ModelCallLedger))
        s.exec(delete(User))
        user = User(email="leaving@x.edu", name="Leaving", password_hash="x")
        s.add(user)
        s.commit()
        uid = user.id

    deleting = Session(engine)  # the DELETE /api/account transaction, not yet committed
    spend_ledger.unlink_user(deleting, uid)
    deleting.delete(deleting.get(User, uid))
    deleting.flush()

    entries: list[int | None] = []

    def streaming_run() -> None:
        entry_id, _ = spend_ledger.reserve(engine, model="m", amount=0.01, project_id=None, user_id=uid)
        entries.append(entry_id)

    t = threading.Thread(target=streaming_run)
    t.start()
    t.join(1.0)
    assert t.is_alive(), "the reservation must wait for the account deletion"
    deleting.commit()
    deleting.close()
    t.join(10)
    with Session(engine) as s:
        rows = s.exec(select(ModelCallLedger)).all()
        assert [r.id for r in rows] == entries
        assert [r.user_id for r in rows] == [None]
        s.exec(delete(ModelCallLedger))
        s.exec(delete(User))
        s.commit()
    engine.dispose()
