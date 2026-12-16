"""`python -m app.cli demo-run`: the demo outputs come from the agents, through the runtime and the ledger.

No real model is called: the scripted demo client stands in for Claude. A subclass that is billed like a real
model is used where the run must look real to the command (pricing, the cap); the scripted one itself is
refused, as is LLM_FAKE.
"""

import pytest
from sqlmodel import Session, func, select

from app import cli
from app.agents import fake_llm, llm
from app.agents.tools import library
from app.db import engine
from app.models import (
    AgentRun,
    DatasetCandidate,
    Milestone,
    Nudge,
    Review,
    ScopeVersion,
)
from app.services.usage_limits import CHARGE


class BilledDemoClient(fake_llm.DemoScriptClient):
    """The demo script, priced like the real model (its token counts are billed)."""

    scripted = False


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv("LLM_FAKE", raising=False)

    async def verified(url):
        return {"ok": True, "status": 200, "url": url}

    monkeypatch.setattr(library, "verify_url", verified)


@pytest.fixture
def billed():
    client = BilledDemoClient(delay=0)
    llm.set_client_factory(lambda: client)
    yield client
    llm.set_client_factory(None)


def _lines():
    out: list[str] = []
    return out, out.append


def _count(model) -> int:
    with Session(engine) as db:
        return db.exec(select(func.count()).select_from(model)).one()


def _charged() -> float:
    with Session(engine) as db:
        return float(db.exec(select(func.coalesce(func.sum(CHARGE), 0.0))).one())


def test_demo_run_produces_every_output_then_skips_them(billed):
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_OK, "\n".join(out)
    with Session(engine) as db:
        assert db.exec(select(ScopeVersion).where(ScopeVersion.accepted)).one().created_by
        shortlisted = db.exec(select(DatasetCandidate).where(DatasetCandidate.status == "shortlisted")).all()
        assert shortlisted
        assert db.exec(select(Milestone)).all()
        review = db.exec(select(Review).where(Review.status == "done")).one()
        assert review.run_id is not None and review.items
        nudge = db.exec(select(Nudge)).one()
        assert nudge.data["source"] == "llm"
        runs = db.exec(select(AgentRun)).all()
    assert {r.trigger for r in runs} >= {"chat", "delegate", "review", "checkin"}
    assert all(r.status == "done" for r in runs)
    total = sum(r.cost_usd for r in runs)
    assert total > 0  # priced through the normal runtime
    assert 0 < _charged() <= 2.00
    text = "\n".join(out)
    assert "Total:" in text and f"${total:.4f}" in text

    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_OK
    assert _count(AgentRun) == len(runs)  # idempotent: every step was already done
    assert sum(": skipped -" in line for line in out) == 5


def test_demo_run_stops_at_the_hard_cap_without_retrying(billed):
    out, emit = _lines()
    # Every call reserves its worst case (max_tokens output) first, which is above this cap.
    assert cli.demo_run(0.10, out=emit) == cli.EXIT_STEP_FAILED
    assert _charged() == 0  # refused before anything was reserved
    with Session(engine) as db:
        runs = db.exec(select(AgentRun)).all()
    assert len(runs) == 1 and runs[0].status == "failed" and "demo-run cap" in runs[0].error
    assert _count(ScopeVersion) == 0 and _count(Milestone) == 0 and _count(Review) == 0
    assert any("scope" in line and "failed" in line for line in out)


def test_demo_run_refuses_llm_fake(monkeypatch, billed):
    monkeypatch.setenv("LLM_FAKE", "1")
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_REFUSED
    assert "LLM_FAKE" in out[0] and _count(AgentRun) == 0


def test_demo_run_refuses_the_scripted_client():
    client = fake_llm.DemoScriptClient(delay=0)
    llm.set_client_factory(lambda: client)
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_REFUSED
    assert _count(AgentRun) == 0


def test_main_requires_a_cap(capsys):
    with pytest.raises(SystemExit):
        cli.main(["demo-run"])
