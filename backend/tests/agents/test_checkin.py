from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import select

from app.agents import llm
from app.agents.seed import ensure_agent_configs
from app.agents.tools.registry import ToolError
from app.config import Settings
from app.models import AgentRun, Health, Milestone, Nudge, Project, Review
from app.services import scheduler as scheduler_mod
from app.services.checkin import CheckinFacts, assess_health, gather_facts, run_checkin

from .fakes import FakeAnthropic, text, turn

TODAY = date(2027, 3, 1)


def facts(**overrides):
    base = dict(
        today=TODAY.isoformat(),
        since="2027-02-22T00:00:00+00:00",
        days_to_deadline=60,
        timeline_elapsed_pct=40,
        milestones_total=5,
        milestones_done=2,
        effort_done_pct=40,
        project_age_days=40,
    )
    base.update(overrides)
    return CheckinFacts(**base)


def overdue(key="M2", days=3, critical=False):
    return {
        "key": key,
        "title": "Baseline",
        "due_date": "2027-02-26",
        "status": "in_progress",
        "on_critical_path": critical,
        "days_overdue": days,
    }


@pytest.mark.parametrize(
    ("kwargs", "expected", "reason"),
    [
        ({}, Health.on_track, "No overdue"),
        ({"overdue": [overdue()]}, Health.at_risk, "3 days overdue"),
        ({"overdue": [overdue(), overdue("M3")]}, Health.behind, "2 milestones are overdue"),
        ({"overdue": [overdue(days=9, critical=True)]}, Health.behind, "Critical-path milestone M2"),
        ({"effort_done_pct": 22}, Health.at_risk, "trails time elapsed"),
        ({"effort_done_pct": 5}, Health.behind, "trails time elapsed"),
        ({"commits_in_window": 0}, Health.at_risk, "No commits since 2027-02-22"),
        ({"commits_in_window": 0, "project_age_days": 3}, Health.on_track, "No overdue"),
        ({"last_review_score": 55.0}, Health.at_risk, "55/100"),
        ({"last_review_score": 30.0}, Health.behind, "30/100"),
        ({"milestones_total": 0, "effort_done_pct": 0}, Health.at_risk, "no milestone plan"),
        (
            {"milestones_total": 0, "effort_done_pct": 0, "timeline_elapsed_pct": 10},
            Health.on_track,
            "No overdue",
        ),
        (
            {"days_to_deadline": 10, "effort_done_pct": 60, "timeline_elapsed_pct": 70},
            Health.at_risk,
            "10 days left",
        ),
        ({"days_to_deadline": -2}, Health.behind, "deadline passed"),
        ({"days_to_deadline": -2, "project_completed": True}, Health.on_track, "No overdue"),
        (
            {
                "due_soon_not_started": [
                    {"key": "M4", "due_date": "2027-03-05", "title": "x", "status": "todo"}
                ]
            },
            Health.at_risk,
            "has not started",
        ),
    ],
)
def test_health_rules(kwargs, expected, reason):
    result = assess_health(facts(**kwargs))
    assert result.health == expected
    assert any(reason in r for r in result.reasons), result.reasons


def add_ms(session, project, key, start, due, status="todo", effort=10, critical=False):
    session.add(
        Milestone(
            project_id=project.id,
            key=key,
            title=key,
            start_date=start,
            due_date=due,
            status=status,
            effort_hours=effort,
            on_critical_path=critical,
        )
    )


async def test_gather_facts(session, project, submission):
    project.start_date, project.deadline = TODAY - timedelta(days=30), TODAY + timedelta(days=30)
    project.last_checkin_at = datetime(2027, 2, 22, 9, 0, tzinfo=UTC)
    session.add(project)
    add_ms(session, project, "M1", TODAY - timedelta(days=30), TODAY - timedelta(days=20), "done", 20)
    add_ms(
        session, project, "M2", TODAY - timedelta(days=20), TODAY - timedelta(days=2), "in_progress", 20, True
    )
    add_ms(session, project, "M3", TODAY, TODAY + timedelta(days=5), "todo", 40)
    session.add(
        Review(
            project_id=project.id,
            submission_id=submission.id,
            checklist_id=1,
            status="done",
            overall_score=64.0,
            verdict="Needs work",
        )
    )
    session.commit()
    seen = {}

    async def counter(url, since):
        seen["args"] = (url, since)
        return 4

    f = await gather_facts(session, project, on=TODAY, commit_counter=counter)
    # the last check-in (22 Feb 09:00) is older than a week before 1 Mar, so it is the window start
    assert seen["args"] == ("https://github.com/ana/sentiment", datetime(2027, 2, 22, 0, 0, tzinfo=UTC))
    assert f.days_to_deadline == 30 and f.timeline_elapsed_pct == 50
    assert f.effort_done_pct == 25 and f.milestones_done == 1
    assert [m["key"] for m in f.overdue] == ["M2"] and f.overdue[0]["days_overdue"] == 2
    assert [m["key"] for m in f.due_soon_not_started] == ["M3"]
    assert f.next_milestone["key"] == "M3"
    assert f.commits_in_window == 4 and f.last_review_score == 64.0
    assert assess_health(f).health == Health.at_risk  # one overdue milestone, 25-point gap


async def test_github_failure_does_not_break_checkin(session, project):
    async def broken(url, since):
        raise ToolError("GitHub API rate limit reached.")

    f = await gather_facts(session, project, commit_counter=broken)
    assert f.commits_in_window is None and "rate limit" in f.commits_error


async def test_run_checkin_without_api_key_uses_template(session, project, monkeypatch):
    llm.set_client_factory(None)
    monkeypatch.setattr(llm.get_settings(), "anthropic_api_key", None)

    async def counter(url, since):
        return 0

    nudge = await run_checkin(session, project, commit_counter=counter)
    session.refresh(project)
    assert nudge.id is not None and nudge.kind == "checkin"
    assert nudge.health == Health.at_risk  # no commits for a week-old project
    assert nudge.data["source"] == "template"
    assert "0 commits since" in nudge.body
    assert project.health == Health.at_risk and project.last_checkin_at is not None
    assert session.exec(select(AgentRun)).all() == []


async def test_run_checkin_with_llm_message_records_a_run(session, project):
    ensure_agent_configs(session)
    fake = FakeAnthropic(
        turn(text("You are on track: 6 commits this week. Next, finish M2 by Friday."), usage=(800, 60, 0, 0))
    )
    llm.set_client_factory(lambda: fake)

    async def counter(url, since):
        return 6

    nudge = await run_checkin(session, project, commit_counter=counter)
    assert nudge.data["source"] == "llm" and nudge.body.startswith("You are on track")
    (call,) = fake.messages.calls
    assert call["output_config"] == {"effort": "low"} and call["thinking"]["type"] == "adaptive"
    assert '"health": "on_track"' in call["messages"][0]["content"]
    run = session.exec(select(AgentRun)).one()
    assert run.trigger == "checkin" and run.status == "done" and run.final_text == nudge.body
    assert run.input_tokens == 800 and run.cost_usd == pytest.approx((800 * 4 + 60 * 20) / 1_000_000)


async def test_run_checkin_falls_back_when_the_model_fails(session, project):
    ensure_agent_configs(session)
    llm.set_client_factory(lambda: FakeAnthropic(RuntimeError("boom")))

    async def counter(url, since):
        return 2

    nudge = await run_checkin(session, project, commit_counter=counter)
    assert nudge.data["source"] == "template"


@pytest.mark.parametrize("kind,charged", [("connection", True), (429, False)])
async def test_checkin_model_failure_charges_only_ambiguous_errors(session, project, kind, charged):
    from app.models import ModelCallLedger

    from .test_ledger import _api_error

    ensure_agent_configs(session)
    llm.set_client_factory(lambda: FakeAnthropic(_api_error(kind)))

    async def counter(url, since):
        return 2

    nudge = await run_checkin(session, project, commit_counter=counter)
    assert nudge.data["source"] == "template"
    (row,) = session.exec(select(ModelCallLedger).where(ModelCallLedger.kind == "call")).all()
    assert row.status == "settled"
    assert (row.actual_usd == row.reserved_usd > 0) if charged else row.actual_usd == 0.0


async def test_run_all_checkins_claims_each_project_once(session, project, monkeypatch):
    calls = []

    async def fake_checkin(s, p, **kw):
        calls.append(p.id)
        return Nudge(project_id=p.id, title="t")

    monkeypatch.setattr(scheduler_mod, "run_checkin", fake_checkin)
    assert await scheduler_mod.run_all_checkins() == 1
    # the claim stamped last_checkin_at, so a second scheduler firing now does nothing
    assert await scheduler_mod.run_all_checkins() == 0
    assert calls == [project.id]
    later = datetime.now(UTC) + timedelta(hours=7)
    assert await scheduler_mod.run_all_checkins(now=later) == 1


def test_claim_is_conditional(session, project):
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=6)
    assert scheduler_mod.claim_project(session, project, now, cutoff) is True
    assert scheduler_mod.claim_project(session, project, now, cutoff) is False


async def test_scheduler_starts_only_when_enabled():
    assert scheduler_mod.start_scheduler(Settings(scheduler_enabled=False)) is None
    sched = scheduler_mod.start_scheduler(Settings(scheduler_enabled=True, checkin_cron="0 9 * * MON"))
    try:
        job = sched.get_job(scheduler_mod.JOB_ID)
        assert job is not None and "day_of_week='mon'" in str(job.trigger)
    finally:
        scheduler_mod.shutdown_scheduler()


def test_commit_window_is_at_least_a_week_and_never_before_the_start(project):
    from app.services.checkin import commit_window_start

    project.start_date = date(2027, 1, 4)
    project.last_checkin_at = datetime(2027, 3, 1, 8, 0, tzinfo=UTC)  # a manual check-in minutes ago
    assert commit_window_start(project, TODAY) == datetime(2027, 2, 22, tzinfo=UTC)
    project.last_checkin_at = datetime(2027, 2, 1, tzinfo=UTC)  # long ago: use it
    assert commit_window_start(project, TODAY) == datetime(2027, 2, 1, tzinfo=UTC)
    project.start_date = date(2027, 2, 26)
    project.last_checkin_at = None
    assert commit_window_start(project, TODAY) == datetime(2027, 2, 26, tzinfo=UTC)


async def test_failed_checkin_releases_the_claim(session, project, monkeypatch):
    async def broken(s, p, **kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(scheduler_mod, "run_checkin", broken)
    assert await scheduler_mod.run_all_checkins() == 0
    session.expire_all()
    assert session.get(Project, project.id).last_checkin_at is None  # the next run will retry


async def test_checkin_without_a_mentor_config_uses_the_configured_model(session, project, monkeypatch):
    """No typed model name: a missing mentor config falls back to DEFAULT_MODEL."""
    from app.config import get_settings
    from app.services.checkin import llm_message

    monkeypatch.setattr(get_settings(), "default_model", "claude-haiku-5-5")
    facts = await gather_facts(session, project, commit_counter=_zero_commits)
    await llm_message(session, project, facts, assess_health(facts), FakeAnthropic(turn(text("Keep going."))))
    run = session.exec(select(AgentRun).where(AgentRun.trigger == "checkin")).one()
    assert run.model == "claude-haiku-5-5"


async def _zero_commits(url, since):
    return 0
