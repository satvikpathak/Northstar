from datetime import date

import pytest

from app.services.scheduler_cpm import (
    PlanTask,
    ScheduleError,
    duration_days,
    schedule,
    topological_order,
    workday_at,
    workdays_between,
)

MON = date(2027, 1, 4)  # a Monday


def _run(tasks, *, team=1, weekly=40, start=MON, deadline=date(2027, 6, 30), buffer=0.0):
    # weekly=40 with team 1 -> 8 h/day, so effort 8*n hours = n working days.
    return schedule(
        tasks, team_size=team, weekly_hours=weekly, start_date=start, deadline=deadline, buffer_pct=buffer
    )


def by_key(result):
    return {t.key: t for t in result.tasks}


def test_single_task():
    r = _run([PlanTask("A", "Only", 16)])
    a = by_key(r)["A"]
    assert (a.duration_days, a.earliest_start, a.earliest_finish, a.slack_days) == (2, 0, 2, 0)
    assert a.start_date == MON and a.due_date == date(2027, 1, 5)
    assert r.critical_path == ["A"]
    assert r.fits_deadline and r.overrun_days == 0
    assert r.project_finish == date(2027, 1, 5)


def test_chain_is_entirely_critical_and_skips_weekends():
    tasks = [PlanTask("A", "a", 24), PlanTask("B", "b", 24, ("A",)), PlanTask("C", "c", 16, ("B",))]
    r = _run(tasks)
    t = by_key(r)
    assert r.critical_path == ["A", "B", "C"]
    assert all(x.slack_days == 0 for x in r.tasks)
    assert t["B"].start_date == date(2027, 1, 7)  # Thursday
    assert t["B"].due_date == date(2027, 1, 11)  # Monday, weekend skipped
    assert t["C"].start_date == date(2027, 1, 12)
    assert r.duration_days == 8


def test_diamond_graph_slack_and_critical_path():
    tasks = [
        PlanTask("A", "Research", 8),
        PlanTask("B", "Build model", 40, ("A",)),
        PlanTask("C", "Collect data", 16, ("A",)),
        PlanTask("D", "Evaluate", 8, ("B", "C")),
    ]
    r = _run(tasks)
    t = by_key(r)
    assert r.critical_path == ["A", "B", "D"]
    assert t["C"].slack_days == 3
    assert t["C"].on_critical_path is False
    assert t["C"].latest_start == 4 and t["C"].earliest_start == 1
    assert t["D"].earliest_start == 6
    assert r.duration_days == 7


def test_parallel_branches_without_dependencies():
    tasks = [PlanTask("X", "long", 40), PlanTask("Y", "short", 8), PlanTask("Z", "mid", 24)]
    r = _run(tasks)
    t = by_key(r)
    assert all(x.earliest_start == 0 for x in r.tasks)
    assert r.critical_path == ["X"]
    assert (t["Y"].slack_days, t["Z"].slack_days) == (4, 2)


def test_cycle_is_detected_with_its_path():
    tasks = [
        PlanTask("A", "a", 8),
        PlanTask("B", "b", 8, ("A", "D")),
        PlanTask("C", "c", 8, ("B",)),
        PlanTask("D", "d", 8, ("C",)),
    ]
    with pytest.raises(ScheduleError, match="Dependency cycle") as exc:
        _run(tasks)
    msg = str(exc.value)
    for key in ("B", "C", "D"):
        assert key in msg
    assert "A ->" not in msg


def test_deadline_overrun_is_reported_in_calendar_days():
    tasks = [PlanTask("A", "a", 80), PlanTask("B", "b", 80, ("A",))]  # 20 working days
    r = _run(tasks, deadline=date(2027, 1, 22))  # Friday of week 3 (15 working days)
    assert r.fits_deadline is False
    assert r.project_finish == date(2027, 1, 29)
    assert r.overrun_days == 7
    assert r.warnings  # 160 h needed vs 120 h available


def test_parallel_work_beyond_team_capacity_does_not_fit():
    # two independent 40 h tasks, one person at 40 h/week, deadline on Friday: CPM finishes Friday,
    # but 80 h of work cannot be done in 40 h of capacity
    r = _run([PlanTask("A", "a", 40), PlanTask("B", "b", 40)], deadline=date(2027, 1, 8))
    assert r.finishes_before_deadline is True
    assert r.within_capacity is False
    assert r.fits_deadline is False and r.overrun_days == 0
    assert "exceeds the team's capacity" in r.warnings[0]


def test_team_capacity_and_buffer_shorten_or_lengthen_durations():
    assert duration_days(40, daily_capacity=8) == 5
    assert duration_days(40, daily_capacity=16) == 3  # 2.5 rounds up
    assert duration_days(40, daily_capacity=8, buffer_pct=20) == 6
    assert duration_days(1, daily_capacity=8) == 1  # never zero
    r = _run([PlanTask("A", "a", 40)], team=2, weekly=40)
    assert r.tasks[0].duration_days == 3
    assert r.daily_capacity_hours == 16


def test_weekend_start_moves_to_monday():
    r = _run([PlanTask("A", "a", 8)], start=date(2027, 1, 2))  # Saturday
    assert r.project_start == MON


@pytest.mark.parametrize(
    ("tasks", "message"),
    [
        ([], "no tasks"),
        ([PlanTask("A", "a", 8), PlanTask("A", "dup", 8)], "Duplicate"),
        ([PlanTask("A", "a", 8, ("Q",))], "unknown task Q"),
        ([PlanTask("A", "a", 8, ("A",))], "depends on itself"),
        ([PlanTask("A", "a", 0)], "positive effort"),
    ],
)
def test_invalid_input(tasks, message):
    with pytest.raises(ScheduleError, match=message):
        _run(tasks)


def test_invalid_parameters():
    with pytest.raises(ScheduleError, match="team_size"):
        _run([PlanTask("A", "a", 8)], team=0)
    with pytest.raises(ScheduleError, match="deadline"):
        _run([PlanTask("A", "a", 8)], deadline=date(2026, 1, 1))
    with pytest.raises(ScheduleError, match="buffer"):
        _run([PlanTask("A", "a", 8)], buffer=150)


def test_topological_order_is_stable():
    tasks = [PlanTask("C", "c", 8), PlanTask("A", "a", 8, ("C",)), PlanTask("B", "b", 8)]
    assert topological_order(tasks) == ["C", "A", "B"]


def test_calendar_helpers_and_to_dict():
    assert workday_at(MON, 5) == date(2027, 1, 11)
    assert workdays_between(MON, date(2027, 1, 10)) == 5
    assert workdays_between(date(2027, 1, 10), MON) == 0
    holiday = date(2027, 1, 5)
    r = schedule(
        [PlanTask("A", "a", 16)],
        team_size=1,
        weekly_hours=40,
        start_date=MON,
        deadline=date(2027, 2, 1),
        holidays=[holiday],
    )
    assert r.tasks[0].due_date == date(2027, 1, 6)
    data = r.to_dict()
    assert data["tasks"][0]["start_date"] == "2027-01-04"
    assert data["critical_path"] == ["A"]
