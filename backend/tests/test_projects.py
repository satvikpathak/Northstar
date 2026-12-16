from datetime import date

from sqlalchemy import event
from sqlmodel import select

from app.db import engine
from app.models import (
    AgentRun,
    AgentStep,
    Milestone,
    Nudge,
    Project,
    ProjectMember,
    Proposal,
    Review,
    ScopeVersion,
    Submission,
)

NEW_PROJECT = {
    "title": "Smart Attendance",
    "idea": "Face recognition attendance for lectures.",
    "course": "CS499",
    "start_date": "2026-01-10",
    "deadline": "2026-05-15",
}


def _milestone(project_id, key, status="todo", effort=10, start=(2026, 1, 10), due=(2026, 2, 1), **extra):
    return Milestone(
        project_id=project_id,
        key=key,
        title=f"Milestone {key}",
        effort_hours=effort,
        start_date=date(*start),
        due_date=date(*due),
        status=status,
        **extra,
    )


def test_create_project_uses_default_checklist(client, student):
    res = client.post("/api/projects", json=NEW_PROJECT, headers=student.headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["owner_id"] == student.id
    assert body["status"] == "ideation"
    assert body["health"] == "unknown"
    default = next(
        c for c in client.get("/api/checklists", headers=student.headers).json() if c["is_default"]
    )
    assert body["checklist_id"] == default["id"]


def test_create_project_validation(client, student):
    bad_dates = NEW_PROJECT | {"deadline": "2026-01-01"}
    assert client.post("/api/projects", json=bad_dates, headers=student.headers).status_code == 422
    missing = {k: v for k, v in NEW_PROJECT.items() if k != "deadline"}
    assert client.post("/api/projects", json=missing, headers=student.headers).status_code == 422
    blank = NEW_PROJECT | {"title": "  "}
    assert client.post("/api/projects", json=blank, headers=student.headers).status_code == 422
    bad_repo = NEW_PROJECT | {"github_url": "https://gitlab.com/a/b"}
    assert client.post("/api/projects", json=bad_repo, headers=student.headers).status_code == 422
    bad_checklist = NEW_PROJECT | {"checklist_id": 999}
    assert client.post("/api/projects", json=bad_checklist, headers=student.headers).status_code == 422
    assert client.post("/api/projects", json=NEW_PROJECT).status_code == 401


def test_github_url_is_normalised(client, student):
    body = NEW_PROJECT | {"github_url": "http://www.github.com/team-x/attendance.git/"}
    res = client.post("/api/projects", json=body, headers=student.headers)
    assert res.status_code == 201
    assert res.json()["github_url"] == "https://github.com/team-x/attendance"


def test_list_projects_shows_only_visible_projects_with_progress(
    client, session, student, other_student, faculty, make_project, add_member
):
    mine = make_project(student, "Mine")
    theirs = make_project(other_student, "Theirs", deadline=date(2026, 4, 1))
    joined = make_project(other_student, "Joined", deadline=date(2026, 6, 1))
    add_member(joined, student)
    session.add_all(
        [
            _milestone(mine.id, "M1", status="done", effort=30),
            _milestone(mine.id, "M2", effort=10, due=(2026, 3, 1)),
            _milestone(mine.id, "M3", effort=60, due=(2026, 2, 15)),
            Nudge(project_id=mine.id, title="Behind on M3"),
            Nudge(project_id=mine.id, title="Old", read=True),
        ]
    )
    session.commit()

    res = client.get("/api/projects", headers=student.headers)
    assert res.status_code == 200
    rows = {r["title"]: r for r in res.json()}
    assert set(rows) == {"Mine", "Joined"}
    assert rows["Mine"]["progress_pct"] == 30  # 30 of 100 effort hours done
    assert rows["Mine"]["next_milestone"]["key"] == "M3"  # open milestone due soonest
    assert rows["Mine"]["open_nudges"] == 1
    assert rows["Joined"]["progress_pct"] == 0
    assert rows["Joined"]["next_milestone"] is None

    staff_rows = client.get("/api/projects", headers=faculty.headers).json()
    assert [r["title"] for r in staff_rows] == ["Theirs", "Mine", "Joined"]  # ordered by deadline
    assert theirs.id in {r["id"] for r in staff_rows}


def test_get_project_detail(client, session, student, project):
    session.add_all(
        [
            ScopeVersion(project_id=project.id, version=1, problem_statement="v1", accepted=True),
            ScopeVersion(project_id=project.id, version=2, problem_statement="v2 draft", accepted=False),
            _milestone(project.id, "M2", start=(2026, 2, 1), due=(2026, 3, 1)),
            _milestone(project.id, "M1", status="done"),
            Proposal(project_id=project.id, kind="scope", title="Draft scope"),
            Proposal(project_id=project.id, kind="plan", title="Old plan", status="rejected"),
        ]
    )
    session.commit()
    res = client.get(f"/api/projects/{project.id}", headers=student.headers)
    assert res.status_code == 200
    body = res.json()
    assert body["scope"]["problem_statement"] == "v1"  # latest accepted wins over a newer draft
    assert [m["key"] for m in body["milestones"]] == ["M1", "M2"]
    assert body["progress_pct"] == 50
    assert body["next_milestone"]["key"] == "M2"
    assert [p["title"] for p in body["pending_proposals"]] == ["Draft scope"]
    assert body["owner"]["email"] == "alice@uni.edu"
    assert "password_hash" not in body["owner"]
    assert body["latest_review"] is None
    assert body["created_at"].endswith(("Z", "+00:00"))


def test_project_access_control(client, student, other_student, faculty, admin, project):
    assert client.get(f"/api/projects/{project.id}", headers=other_student.headers).status_code == 404
    assert (
        client.patch(
            f"/api/projects/{project.id}", json={"title": "x"}, headers=other_student.headers
        ).status_code
        == 404
    )
    assert client.delete(f"/api/projects/{project.id}", headers=other_student.headers).status_code == 404
    assert client.get(f"/api/projects/{project.id}", headers=faculty.headers).status_code == 200
    assert client.get(f"/api/projects/{project.id}", headers=admin.headers).status_code == 200
    assert client.get("/api/projects/9999", headers=student.headers).status_code == 404


def test_patch_project(client, student, project):
    res = client.patch(
        f"/api/projects/{project.id}",
        json={"title": "Leaf Doctor", "status": "in_progress", "github_url": "https://github.com/a/b"},
        headers=student.headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert (body["title"], body["status"], body["github_url"]) == (
        "Leaf Doctor",
        "in_progress",
        "https://github.com/a/b",
    )
    cleared = client.patch(
        f"/api/projects/{project.id}", json={"github_url": None, "course": None}, headers=student.headers
    )
    assert cleared.status_code == 200
    assert (cleared.json()["github_url"], cleared.json()["course"]) == (None, "")

    url = f"/api/projects/{project.id}"
    assert client.patch(url, json={"deadline": "2025-12-01"}, headers=student.headers).status_code == 422
    assert client.patch(url, json={"title": None}, headers=student.headers).status_code == 422
    assert client.patch(url, json={"status": "done-ish"}, headers=student.headers).status_code == 422
    assert client.patch(url, json={"checklist_id": 4242}, headers=student.headers).status_code == 422


def test_delete_project_cascades(client, session, student, add_member, other_student, project):
    add_member(project, other_student)
    milestone = _milestone(project.id, "M1")
    run = AgentRun(project_id=project.id, agent="mentor")
    session.add_all([milestone, run])
    session.commit()
    child_run = AgentRun(project_id=project.id, agent="scope", parent_run_id=run.id)
    sub = Submission(project_id=project.id, kind="text", text="draft", milestone_id=milestone.id)
    session.add_all([child_run, sub, Nudge(project_id=project.id, title="n")])
    session.commit()
    session.add_all(
        [
            AgentStep(run_id=run.id, idx=0, type="text"),
            Review(project_id=project.id, submission_id=sub.id, checklist_id=1, run_id=run.id),
        ]
    )
    session.commit()

    # Members may not delete the project.
    assert client.delete(f"/api/projects/{project.id}", headers=other_student.headers).status_code == 403
    project_id = project.id
    assert client.delete(f"/api/projects/{project_id}", headers=student.headers).status_code == 204
    session.expire_all()
    assert session.get(Project, project_id) is None
    for model in (Milestone, AgentRun, AgentStep, Submission, Review, Nudge, ProjectMember):
        assert session.exec(select(model)).all() == [], model.__name__


def test_admin_can_delete_but_faculty_cannot(client, faculty, admin, project):
    assert client.delete(f"/api/projects/{project.id}", headers=faculty.headers).status_code == 403
    assert client.delete(f"/api/projects/{project.id}", headers=admin.headers).status_code == 204


def test_members(client, student, other_student, make_user, project):
    url = f"/api/projects/{project.id}/members"
    res = client.post(url, json={"email": "BOB@uni.edu"}, headers=student.headers)
    assert res.status_code == 201
    assert res.json()["id"] == other_student.id
    # The new member now sees the project.
    assert client.get(f"/api/projects/{project.id}", headers=other_student.headers).status_code == 200
    assert [p["id"] for p in client.get("/api/projects", headers=other_student.headers).json()] == [
        project.id
    ]

    assert client.post(url, json={"email": "bob@uni.edu"}, headers=student.headers).status_code == 409
    assert client.post(url, json={"email": "alice@uni.edu"}, headers=student.headers).status_code == 409
    assert client.post(url, json={"email": "ghost@uni.edu"}, headers=student.headers).status_code == 404
    assert client.post(url, json={"email": "nope"}, headers=student.headers).status_code == 422

    carol = make_user("carol@uni.edu")
    # A member (not the owner) cannot add people.
    assert client.post(url, json={"email": "carol@uni.edu"}, headers=other_student.headers).status_code == 403
    # Outsiders get 404, not 403.
    assert client.post(url, json={"email": "bob@uni.edu"}, headers=carol.headers).status_code == 404

    detail = client.get(f"/api/projects/{project.id}", headers=student.headers).json()
    assert [m["email"] for m in detail["members"]] == ["bob@uni.edu"]

    assert client.delete(f"{url}/{other_student.id}", headers=other_student.headers).status_code == 204
    assert client.get(f"/api/projects/{project.id}", headers=other_student.headers).status_code == 404
    assert client.delete(f"{url}/{other_student.id}", headers=student.headers).status_code == 404


def test_project_list_query_count_does_not_grow_with_projects(
    client, session, faculty, student, make_project
):
    def count_queries() -> int:
        statements = []

        def on_execute(*_args):
            statements.append(1)

        event.listen(engine, "before_cursor_execute", on_execute)
        try:
            assert client.get("/api/projects", headers=faculty.headers).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", on_execute)
        return len(statements)

    make_project(student, "One")
    session.add(_milestone(1, "M1"))
    session.commit()
    few = count_queries()
    for i in range(5):
        project = make_project(student, f"More {i}")
        session.add_all([_milestone(project.id, "M1"), Nudge(project_id=project.id, title="n")])
    session.commit()
    assert count_queries() == few


def test_delete_project_releases_child_runs_in_other_projects(
    client, session, student, make_project, project
):
    other = make_project(student, "Other")
    parent = AgentRun(project_id=project.id, agent="mentor")
    session.add(parent)
    session.commit()
    child = AgentRun(project_id=other.id, agent="scope", parent_run_id=parent.id)
    session.add(child)
    session.commit()
    assert client.delete(f"/api/projects/{project.id}", headers=student.headers).status_code == 204
    session.expire_all()
    assert session.get(AgentRun, child.id).parent_run_id is None
