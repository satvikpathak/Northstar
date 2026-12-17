"""`python -m app.cli demo-run`: the demo outputs come from the agents, through the runtime and the ledger.

No real model is called: the scripted demo client stands in for Claude. A subclass that is billed like a real
model is used where the run must look real to the command (pricing, the cap); the scripted one itself is
refused, as is LLM_FAKE.
"""

import asyncio
from types import SimpleNamespace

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
    Project,
    Review,
    ScopeVersion,
    Submission,
)
from app.seeds.loader import seed_checklists, seed_demo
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


class LoopBoundClient(BilledDemoClient):
    """Records every event loop it streams on: a real client's connection pool works on one loop only."""

    def __init__(self):
        super().__init__(delay=0)
        self.loops: set[int] = set()
        inner = self.messages.stream

        def stream(**request):
            self.loops.add(id(asyncio.get_running_loop()))
            return inner(**request)

        self.messages = SimpleNamespace(stream=stream)
        self.beta = SimpleNamespace(messages=self.messages)


def test_demo_run_never_reuses_a_real_client_across_event_loops(monkeypatch):
    """Each in-process request runs on its own loop, so the cached client must not carry over."""
    from app.config import get_settings

    built: list[LoopBoundClient] = []

    def build(key, **options):
        built.append(LoopBoundClient())
        return built[-1]

    llm.set_client_factory(None)
    llm.forget_client()
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test-not-a-real-key")
    monkeypatch.setattr(llm, "_build_client", build)
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_OK, "\n".join(out)
    used = [c for c in built if c.loops]
    assert len(used) >= 5 and all(len(c.loops) == 1 for c in used)
    llm.forget_client()


def test_demo_run_refuses_a_project_with_hand_typed_outputs(billed):
    with Session(engine) as db:
        seed_checklists(db)
        seed_demo(db)
        project = db.exec(select(Project)).one()
        submission = db.exec(select(Submission)).one()
        db.add(
            Review(
                project_id=project.id,
                submission_id=submission.id,
                checklist_id=project.checklist_id,
                status="done",
            )
        )
        db.commit()
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_REFUSED
    assert "no agent produced" in out[-1] and "review with no reviewer run" in out[-1]
    assert _count(AgentRun) == 0


def test_demo_run_fails_when_the_fit_scores_are_not_from_ml(billed, monkeypatch):
    from app.ml import refresh, service

    def boom(*args, **kwargs):
        raise RuntimeError("encoder not loaded")

    for module in (service, refresh):
        monkeypatch.setattr(module, "rescore_project", boom)
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_STEP_FAILED
    assert any(line.startswith("datasets") and "no ML fit score" in line for line in out)
    assert _count(DatasetCandidate) and not _count(Milestone)


def test_max_tokens_applies_to_the_run_only(billed):
    from app.config import get_settings

    configured = get_settings().agent_max_tokens
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit, max_tokens=4000) == cli.EXIT_OK
    assert "(4000 output tokens)" in out[0] or any("(4000 output tokens)" in line for line in out)
    assert get_settings().agent_max_tokens == configured


def test_demo_run_fails_the_step_when_a_delegated_specialist_fails(billed, monkeypatch):
    """The mentor finishes, but the Dataset Scout it delegated to was cut off (here: refused by a cap once it
    had saved a dataset). The step must fail, not shortlist the partial result and report "done"."""
    from app.services import spend_ledger
    from app.services.usage_limits import LimitExceeded

    original = spend_ledger.reserve

    def refuse_the_scout_after_its_first_save(engine_, *, run_id=None, **kwargs):
        with Session(engine) as db:
            run = db.get(AgentRun, run_id) if run_id else None
            saved = db.exec(select(func.count()).select_from(DatasetCandidate)).one()
        if run is not None and run.agent == "datasets" and saved:
            return None, LimitExceeded("test cap: the Dataset Scout is out of budget", 0)
        return original(engine_, run_id=run_id, **kwargs)

    monkeypatch.setattr(spend_ledger, "reserve", refuse_the_scout_after_its_first_save)
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_STEP_FAILED, "\n".join(out)
    with Session(engine) as db:
        scout = db.exec(select(AgentRun).where(AgentRun.agent == "datasets")).one()
        assert scout.status == "failed"
        assert db.exec(select(DatasetCandidate)).all()  # it did save something before it was cut off
        assert not db.exec(select(DatasetCandidate).where(DatasetCandidate.status == "shortlisted")).all()
        assert not db.exec(select(Milestone)).all()  # the command stopped at the failed step
    failed = [line for line in out if line.startswith("datasets") and "failed" in line]
    assert failed and f"run {scout.id}" in failed[0] and "test cap" in failed[0], "\n".join(out)

    # Run again with budget: the cut-off Scout's partial candidates must not be shortlisted as they are; the
    # step scouts again (saved URLs are de-duplicated) and only then shortlists.
    monkeypatch.setattr(spend_ledger, "reserve", original)
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_OK, "\n".join(out)
    with Session(engine) as db:
        scouts = db.exec(select(AgentRun).where(AgentRun.agent == "datasets").order_by(AgentRun.id)).all()
        assert [r.status for r in scouts] == ["failed", "done"]
        assert db.exec(select(DatasetCandidate).where(DatasetCandidate.status == "shortlisted")).all()


def test_demo_run_does_not_accept_a_draft_from_a_failed_planner_run(billed, monkeypatch):
    """The planner saved its plan proposal, then was cut off. A later demo-run must not accept that draft
    without a model call: it asks for a plan again and accepts the proposal of a run that finished."""
    from app.models import Proposal
    from app.services import spend_ledger
    from app.services.usage_limits import LimitExceeded

    original = spend_ledger.reserve

    def refuse_the_planner_after_its_proposal(engine_, *, run_id=None, **kwargs):
        with Session(engine) as db:
            run = db.get(AgentRun, run_id) if run_id else None
            proposed = db.exec(select(Proposal).where(Proposal.kind == "plan")).first()
        if run is not None and run.agent == "planner" and proposed is not None:
            return None, LimitExceeded("test cap: the planner is out of budget", 0)
        return original(engine_, run_id=run_id, **kwargs)

    monkeypatch.setattr(spend_ledger, "reserve", refuse_the_planner_after_its_proposal)
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_STEP_FAILED, "\n".join(out)
    assert any(line.startswith("plan") and "failed" in line for line in out), "\n".join(out)
    assert not _count(Milestone)

    monkeypatch.setattr(spend_ledger, "reserve", original)
    out, emit = _lines()
    assert cli.demo_run(2.00, out=emit) == cli.EXIT_OK, "\n".join(out)
    with Session(engine) as db:
        planners = db.exec(select(AgentRun).where(AgentRun.agent == "planner").order_by(AgentRun.id)).all()
        assert [r.status for r in planners] == ["failed", "done"]
        accepted = db.exec(
            select(Proposal).where(Proposal.kind == "plan", Proposal.status == "accepted")
        ).one()
        assert accepted.run_id == planners[-1].id
