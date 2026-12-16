"""Fixtures for lane B tests. Each test starts from empty tables (in-memory SQLite shared engine)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlmodel import Session, SQLModel

from app import models  # noqa: F401
from app.agents import llm
from app.auth import create_token, hash_password
from app.db import engine
from app.models import Checklist, Project, Role, Submission, User

CHECKLIST_ITEMS = [
    {
        "id": "problem",
        "title": "Clear problem statement",
        "description": "",
        "stage": "proposal",
        "weight": 2,
        "evidence": "A paragraph stating the problem",
    },
    {
        "id": "data",
        "title": "Dataset identified",
        "description": "",
        "stage": "any",
        "weight": 1,
        "evidence": "Named dataset with link",
    },
    {
        "id": "tests",
        "title": "Automated tests",
        "description": "",
        "stage": "final",
        "weight": 1,
        "evidence": "tests/ directory",
    },
]


@pytest.fixture(autouse=True)
def _clean_db():
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    yield
    llm.set_client_factory(None)
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)


@pytest.fixture
def session():
    with Session(engine) as s:
        yield s


def make_user(session: Session, email: str, role: Role = Role.student) -> User:
    user = User(
        email=email, name=email.split("@")[0].title(), role=role, password_hash=hash_password("pw123456")
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


@pytest.fixture
def student(session):
    return make_user(session, "ana@uni.test")


@pytest.fixture
def faculty(session):
    return make_user(session, "prof@uni.test", Role.faculty)


@pytest.fixture
def admin(session):
    return make_user(session, "admin@uni.test", Role.admin)


@pytest.fixture
def checklist(session):
    c = Checklist(slug="default", name="Default rubric", items=CHECKLIST_ITEMS, is_default=True)
    session.add(c)
    session.commit()
    session.refresh(c)
    return c


@pytest.fixture
def project(session, student, checklist):
    p = Project(
        owner_id=student.id,
        title="Sentiment of product reviews",
        idea="Classify Amazon product reviews by sentiment and explain the predictions.",
        team_size=2,
        weekly_hours=10,
        start_date=date.today() - timedelta(days=14),
        deadline=date.today() + timedelta(days=70),
        github_url="https://github.com/ana/sentiment",
        checklist_id=checklist.id,  # explicit, so a seeded default checklist never takes over
    )
    session.add(p)
    session.commit()
    session.refresh(p)
    return p


@pytest.fixture
def submission(session, project):
    s = Submission(
        project_id=project.id,
        kind="text",
        stage="proposal",
        title="Proposal draft",
        text="Problem: reviews are noisy. We will use the IMDB dataset (https://huggingface.co/datasets/imdb).",
    )
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user)}"}


PRIVATE_HOSTS = {"intranet.corp.test": ["10.1.2.3"], "rebind.test": ["93.184.216.34", "127.0.0.1"]}
_PUBLIC_IPS: dict[str, str] = {}


def public_ip(host: str) -> str:
    """A stable fake public address per host name."""
    return _PUBLIC_IPS.setdefault(
        host, f"93.184.{200 + len(_PUBLIC_IPS) // 250}.{10 + len(_PUBLIC_IPS) % 250}"
    )


def pin(url: str) -> str:
    """The URL verify_url actually requests: same path, host replaced by the checked address."""
    import httpx

    parsed = httpx.URL(url)
    return str(parsed.copy_with(host=public_ip(parsed.host)))


@pytest.fixture(autouse=True)
def _static_dns():
    """Tests never resolve real DNS: every host is public except a few deliberately internal names."""
    from app.agents.tools import web

    async def resolver(host: str) -> list[str]:
        return PRIVATE_HOSTS.get(host) or [public_ip(host)]

    web.set_resolver(resolver)
    yield
    web.set_resolver(None)


def ctx_for(session, project, agent="datasets", **extra):
    from app.agents.tools.registry import ToolContext

    return ToolContext(session=session, project=project, run_id=None, agent=agent, extra=dict(extra))
