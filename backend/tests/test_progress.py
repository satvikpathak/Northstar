from datetime import date
from types import SimpleNamespace

from app.models import Milestone
from app.services.progress import next_milestone, progress_for_projects, progress_pct


def _m(key, status="todo", effort=0, due=(2026, 3, 1), start=(2026, 1, 1)):
    return SimpleNamespace(
        id=key,
        key=key,
        title=key,
        status=status,
        effort_hours=effort,
        due_date=date(*due),
        start_date=date(*start),
    )


def test_progress_is_weighted_by_effort():
    assert progress_pct([]) == 0
    assert progress_pct([_m("a", "done", 10), _m("b", "todo", 30)]) == 25
    assert progress_pct([_m("a", "done", 40), _m("b", "in_progress", 10)]) == 80


def test_progress_counts_milestones_when_no_effort_is_known():
    assert progress_pct([_m("a", "done"), _m("b"), _m("c")]) == 33


def test_next_milestone_skips_done_and_picks_soonest_due():
    ms = [
        _m("a", "done", due=(2026, 1, 5)),
        _m("b", due=(2026, 4, 1)),
        _m("c", "in_progress", due=(2026, 2, 1)),
    ]
    assert next_milestone(ms).key == "c"
    assert next_milestone([_m("a", "done")]) is None


def test_progress_for_projects_single_query(session, project, make_project, student):
    empty = make_project(student, "Empty")
    session.add_all(
        [
            Milestone(
                project_id=project.id,
                key="M1",
                title="One",
                effort_hours=5,
                status="done",
                start_date=date(2026, 1, 5),
                due_date=date(2026, 1, 20),
            ),
            Milestone(
                project_id=project.id,
                key="M2",
                title="Two",
                effort_hours=15,
                start_date=date(2026, 1, 20),
                due_date=date(2026, 2, 20),
            ),
        ]
    )
    session.commit()
    result = progress_for_projects(session, [project.id, empty.id])
    assert result[project.id].progress_pct == 25
    assert result[project.id].next_milestone["key"] == "M2"
    assert result[empty.id].progress_pct == 0
    assert result[empty.id].next_milestone is None
    assert progress_for_projects(session, []) == {}
