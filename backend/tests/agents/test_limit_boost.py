"""Limit boost window: higher caps only inside [LIMIT_BOOST_START, LIMIT_BOOST_END), normal caps outside it,
applied the same way by the pre-run checks and by the spend ledger that reserves each model call."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings
from app.models import ModelCallLedger
from app.services import spend_ledger
from app.services.limit_boost import boost_active, effective_limit
from app.services.usage_limits import global_budget_exceeded, project_budget_exceeded, user_rate_exceeded

START = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
END = START + timedelta(days=1)
INSIDE = START + timedelta(hours=6)


@pytest.fixture
def boost(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "max_daily_cost_usd_global", 5.0)
    monkeypatch.setattr(s, "max_daily_cost_usd_per_project", 2.5)
    monkeypatch.setattr(s, "max_runs_per_hour_per_user", 10)
    monkeypatch.setattr(s, "agent_run_rate_limit_ip", 10)
    monkeypatch.setattr(s, "limit_boost_start", START)
    monkeypatch.setattr(s, "limit_boost_end", END)
    monkeypatch.setattr(s, "boost_max_daily_cost_usd_global", 60.0)
    monkeypatch.setattr(s, "boost_max_daily_cost_usd_per_project", 30.0)
    monkeypatch.setattr(s, "boost_max_runs_per_hour_per_user", 60)
    monkeypatch.setattr(s, "boost_agent_run_rate_limit_ip", 100)
    return s


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (START - timedelta(seconds=1), False),
        (START, True),
        (INSIDE, True),
        (END - timedelta(seconds=1), True),
        (END, False),  # the end is excluded
    ],
)
def test_window_edges(boost, when, expected):
    assert boost_active(when) is expected


def test_every_boostable_limit_switches_inside_the_window_only(boost):
    pairs = {
        "max_daily_cost_usd_global": (5.0, 60.0),
        "max_daily_cost_usd_per_project": (2.5, 30.0),
        "max_runs_per_hour_per_user": (10, 60),
        "agent_run_rate_limit_ip": (10, 100),
    }
    for name, (normal, boosted) in pairs.items():
        assert effective_limit(name, START - timedelta(minutes=1)) == normal
        assert effective_limit(name, INSIDE) == boosted
        assert effective_limit(name, END) == normal


def test_unset_boost_value_keeps_the_normal_limit(boost, monkeypatch):
    monkeypatch.setattr(boost, "boost_max_daily_cost_usd_per_project", None)
    assert effective_limit("max_daily_cost_usd_per_project", INSIDE) == 2.5


def test_no_window_means_no_boost(boost, monkeypatch):
    monkeypatch.setattr(boost, "limit_boost_end", None)
    assert effective_limit("max_daily_cost_usd_global", INSIDE) == 5.0


def test_naive_times_are_read_as_utc(boost, monkeypatch):
    monkeypatch.setattr(boost, "limit_boost_start", START.replace(tzinfo=None))
    monkeypatch.setattr(boost, "limit_boost_end", END.replace(tzinfo=None))
    assert boost_active(INSIDE)


def test_unknown_limit_name_is_refused(boost):
    with pytest.raises(KeyError):
        effective_limit("max_upload_mb", INSIDE)


def _engine_with_spend(tmp_path, usd: float, project_id: int | None = None):
    engine = create_engine(f"sqlite:///{tmp_path / 'boost.db'}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    return engine


def _spent(session: Session, when: datetime, usd: float, project_id: int | None = None) -> None:
    session.add(
        ModelCallLedger(
            created_at=when,
            kind="call",
            status="settled",
            model="m",
            reserved_usd=usd,
            actual_usd=usd,
            project_id=project_id,
        )
    )
    session.commit()


def test_pre_run_checks_use_the_boosted_caps(boost, tmp_path):
    engine = _engine_with_spend(tmp_path, 0)
    with Session(engine) as s:
        _spent(
            s, INSIDE - timedelta(hours=1), 8.0, project_id=7
        )  # above both normal caps, below boosted ones
        assert global_budget_exceeded(s, INSIDE) is None
        assert project_budget_exceeded(s, 7, INSIDE) is None
        after = END + timedelta(hours=1)
        _spent(s, after - timedelta(minutes=5), 8.0, project_id=7)
        assert global_budget_exceeded(s, after) is not None  # back on the normal $5 cap
        assert project_budget_exceeded(s, 7, after) is not None


def test_hourly_run_limit_uses_the_boosted_value(boost, tmp_path):
    engine = _engine_with_spend(tmp_path, 0)
    with Session(engine) as s:
        for i in range(12):  # above the normal 10, below the boosted 60
            s.add(
                ModelCallLedger(
                    created_at=INSIDE - timedelta(minutes=i),
                    kind="run_start",
                    user_id=1,
                    status="settled",
                    model="m",
                )
            )
        s.commit()
        assert user_rate_exceeded(s, 1, INSIDE) is None
    boost.limit_boost_end = INSIDE  # window closed: the same 12 runs now pass the normal limit of 10
    with Session(engine) as s:
        assert user_rate_exceeded(s, 1, INSIDE) is not None


def test_ledger_reservation_uses_the_boosted_caps(boost, tmp_path, monkeypatch):
    engine = _engine_with_spend(tmp_path, 0)
    with Session(engine) as s:
        _spent(s, INSIDE - timedelta(hours=1), 6.0)
    monkeypatch.setattr(spend_ledger, "clock", lambda: INSIDE)
    entry, problem = spend_ledger.reserve(engine, model="m", amount=1.0, project_id=None, user_id=None)
    assert problem is None and entry is not None  # $7 of the boosted $60
    monkeypatch.setattr(
        spend_ledger, "clock", lambda: INSIDE.replace(day=17)
    )  # the day before: normal $5 cap
    with Session(engine) as s:
        _spent(s, INSIDE.replace(day=17) - timedelta(hours=1), 6.0)
    entry, problem = spend_ledger.reserve(engine, model="m", amount=1.0, project_id=None, user_id=None)
    assert entry is None and problem is not None


def test_blank_boost_env_vars_mean_unset_and_iso_times_parse(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("LIMIT_BOOST_START", "2026-12-18T00:00:00Z")
    monkeypatch.setenv("LIMIT_BOOST_END", "")
    monkeypatch.setenv("BOOST_MAX_DAILY_COST_USD_GLOBAL", "  ")
    monkeypatch.setenv("BOOST_MAX_RUNS_PER_HOUR_PER_USER", "60")
    s = Settings()
    assert s.limit_boost_start == START
    assert s.limit_boost_end is None
    assert s.boost_max_daily_cost_usd_global is None
    assert s.boost_max_runs_per_hour_per_user == 60
