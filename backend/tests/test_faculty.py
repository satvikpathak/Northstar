from datetime import date

from sqlalchemy import event

from app.db import engine
from app.models import AgentRun, Health, Milestone, Nudge, Proposal, Review, Submission


def test_overview_requires_staff(client, student):
    assert client.get("/api/faculty/overview", headers=student.headers).status_code == 403
    assert client.get("/api/faculty/overview").status_code == 401


def test_overview_empty(client, faculty):
    assert client.get("/api/faculty/overview", headers=faculty.headers).json() == []


def test_overview_aggregates_every_project(
    client, session, student, other_student, faculty, admin, make_project, add_member
):
    p1 = make_project(student, "Leaf Doctor", health=Health.at_risk)
    make_project(other_student, "Attendance", deadline=date(2026, 3, 1))
    add_member(p1, other_student)
    sub = Submission(project_id=p1.id, kind="text", text="r")
    session.add(sub)
    session.commit()
    session.add_all(
        [
            Milestone(
                project_id=p1.id,
                key="M1",
                title="a",
                effort_hours=10,
                status="done",
                start_date=date(2026, 1, 5),
                due_date=date(2026, 1, 20),
            ),
            Milestone(
                project_id=p1.id,
                key="M2",
                title="b",
                effort_hours=30,
                start_date=date(2026, 1, 21),
                due_date=date(2026, 2, 20),
            ),
            Review(
                project_id=p1.id,
                submission_id=sub.id,
                checklist_id=1,
                status="done",
                overall_score=55.0,
                verdict="Needs work",
            ),
            Nudge(project_id=p1.id, title="Behind"),
            Proposal(project_id=p1.id, kind="scope", title="s"),
            AgentRun(project_id=p1.id, agent="mentor", cost_usd=0.0125),
            AgentRun(project_id=p1.id, agent="scope", cost_usd=0.02),
        ]
    )
    session.commit()
    session.add(
        Review(
            project_id=p1.id,
            submission_id=sub.id,
            checklist_id=1,
            status="done",
            overall_score=72.5,
            verdict="On track",
        )
    )
    session.add(Review(project_id=p1.id, submission_id=sub.id, checklist_id=1, status="running"))
    session.commit()

    statements = []

    def count(*_args):
        statements.append(1)

    event.listen(engine, "before_cursor_execute", count)
    try:
        res = client.get("/api/faculty/overview", headers=faculty.headers)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert res.status_code == 200
    # A fixed number of queries regardless of how many projects there are (no N+1).
    assert len(statements) <= 10

    rows = res.json()
    assert [r["title"] for r in rows] == ["Attendance", "Leaf Doctor"]
    leaf = rows[1]
    assert leaf["owner"]["email"] == "alice@uni.edu"
    assert leaf["member_count"] == 2
    assert leaf["health"] == "at_risk"
    assert leaf["progress_pct"] == 25
    assert leaf["next_milestone"]["key"] == "M2"
    assert leaf["open_nudges"] == 1
    assert leaf["pending_proposals"] == 1
    assert leaf["last_review_score"] == 72.5  # newest finished review, not the running one
    assert leaf["last_review"]["verdict"] == "On track"
    assert leaf["runs_count"] == 2
    assert leaf["runs_cost_usd"] == 0.0325

    empty = rows[0]
    assert (empty["progress_pct"], empty["runs_count"], empty["runs_cost_usd"]) == (0, 0, 0.0)
    assert empty["last_review"] is None and empty["last_review_score"] is None

    assert client.get("/api/faculty/overview", headers=admin.headers).status_code == 200


def test_overview_picks_newest_review_by_time_not_id(client, session, student, faculty, project):
    from datetime import UTC, datetime, timedelta

    sub = Submission(project_id=project.id, kind="text", text="r")
    session.add(sub)
    session.commit()
    now = datetime.now(UTC)
    session.add(
        Review(
            project_id=project.id,
            submission_id=sub.id,
            checklist_id=1,
            status="done",
            overall_score=80.0,
            created_at=now,
        )
    )
    session.commit()
    session.add(
        Review(
            project_id=project.id,
            submission_id=sub.id,
            checklist_id=1,
            status="done",
            overall_score=40.0,
            created_at=now - timedelta(days=3),
        )
    )  # imported, older
    session.commit()
    row = client.get("/api/faculty/overview", headers=faculty.headers).json()[0]
    detail = client.get(f"/api/projects/{project.id}", headers=student.headers).json()
    assert row["last_review_score"] == detail["latest_review"]["overall_score"] == 80.0
