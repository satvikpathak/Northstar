import os
import threading

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault("SEED_DEMO", "false")
os.environ.setdefault("ML_ENCODER", "hash")  # tests that need the real model build it
os.environ.setdefault("JWT_SECRET", "test-only-secret-that-is-at-least-32-bytes-long")

from datetime import date  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import NamedTuple  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

from app.auth import create_token, hash_password  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Project, ProjectMember, Role, User  # noqa: E402

PASSWORD = "password123"
_PASSWORD_HASH = hash_password(PASSWORD)  # bcrypt is slow on purpose: hash once for all fixture users


class Actor(NamedTuple):
    user: User
    headers: dict[str, str]

    @property
    def id(self) -> int:
        return self.user.id


@pytest.fixture(autouse=True)
def _fresh_db(tmp_path, monkeypatch):
    """Every test gets empty tables and its own upload directory."""
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path / "uploads"))
    yield
    _join_ml_background_threads()


def _join_ml_background_threads(timeout_s: float = 10.0) -> None:
    """Let the ML layer's detached threads (warm-up, refresh/indexing, deferred rescores) of this test finish.

    They share the in-memory SQLite connection (StaticPool); one still writing when the next test drops and
    recreates the tables can roll back that test's fixture rows. The ML pool's idle workers (``ml_<n>``) are
    left alone: they never exit.
    """
    for thread in threading.enumerate():
        if thread is threading.current_thread() or not thread.daemon:
            continue
        name = thread.name
        if name.startswith("ml-") or "_rescore_when_ready" in name:
            thread.join(timeout_s)


@pytest.fixture(autouse=True)
def _ml_background_inline(request, monkeypatch):
    """Outside tests/ml, run the ML layer's background work (upload indexing, project refreshes) inline.

    The tests share one in-memory SQLite connection (StaticPool); a detached ML thread using it at the same
    time as the test can commit or roll back the test's own rows (a submission that vanishes, a fixture user
    that cannot be refreshed). tests/ml covers the detached threads themselves and keeps them.
    """
    if "ml" in request.node.path.relative_to(Path(__file__).parent).parts[:-1]:
        yield
        return
    import app.ml.refresh
    import app.ml.warmup

    def inline(fn, /, *args, detach: bool = False):
        return fn(*args)

    monkeypatch.setattr(app.ml.warmup, "run_when_ready", inline)
    monkeypatch.setattr(app.ml.refresh, "run_when_ready", inline)
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:  # runs the lifespan (init_db + checklist seeding)
        yield test_client


@pytest.fixture
def session():
    with Session(engine, expire_on_commit=False) as db:
        yield db


@pytest.fixture
def make_user(session):
    def _make(email: str, role: Role = Role.student, name: str | None = None) -> Actor:
        user = User(
            email=email, name=name or email.split("@")[0].title(), role=role, password_hash=_PASSWORD_HASH
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return Actor(user, {"Authorization": f"Bearer {create_token(user)}"})

    return _make


@pytest.fixture
def student(make_user) -> Actor:
    return make_user("alice@uni.edu", name="Alice")


@pytest.fixture
def other_student(make_user) -> Actor:
    return make_user("bob@uni.edu", name="Bob")


@pytest.fixture
def faculty(make_user) -> Actor:
    return make_user("prof@uni.edu", Role.faculty, name="Prof Rao")


@pytest.fixture
def admin(make_user) -> Actor:
    return make_user("admin@uni.edu", Role.admin, name="Admin")


@pytest.fixture
def make_project(session):
    def _make(owner: Actor, title: str = "Crop Disease Detection", **fields) -> Project:
        values = {
            "idea": "Classify plant leaf diseases from photos.",
            "start_date": date(2026, 1, 5),
            "deadline": date(2026, 5, 1),
        } | fields
        project = Project(owner_id=owner.id, title=title, **values)
        session.add(project)
        session.commit()
        session.refresh(project)
        return project

    return _make


@pytest.fixture
def project(make_project, student) -> Project:
    return make_project(student)


@pytest.fixture
def add_member(session):
    def _add(project: Project, actor: Actor) -> None:
        session.add(ProjectMember(project_id=project.id, user_id=actor.id))
        session.commit()

    return _add
