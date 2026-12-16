from datetime import date

from app.models import Milestone, Project, ProjectStatus


def _milestones(session, project_id):
    rows = [
        Milestone(
            project_id=project_id,
            key="M2",
            title="Baseline",
            start_date=date(2026, 2, 1),
            due_date=date(2026, 2, 20),
            effort_hours=20,
        ),
        Milestone(
            project_id=project_id,
            key="M1",
            title="Data",
            start_date=date(2026, 1, 5),
            due_date=date(2026, 1, 30),
            effort_hours=10,
            on_critical_path=True,
        ),
    ]
    session.add_all(rows)
    session.commit()
    return rows


def test_list_milestones_ordered_by_start(client, session, student, project):
    _milestones(session, project.id)
    res = client.get(f"/api/projects/{project.id}/milestones", headers=student.headers)
    assert res.status_code == 200
    assert [m["key"] for m in res.json()] == ["M1", "M2"]


def test_patch_milestone_done_sets_completed_at(client, session, student, project):
    m2, _ = _milestones(session, project.id)
    url = f"/api/projects/{project.id}/milestones/{m2.id}"
    res = client.patch(url, json={"status": "done"}, headers=student.headers)
    assert res.status_code == 200
    assert res.json()["completed_at"] is not None
    session.expire_all()
    assert session.get(Project, project.id).status == ProjectStatus.in_progress

    res = client.patch(url, json={"status": "in_progress", "title": "Baseline CNN"}, headers=student.headers)
    assert res.json()["completed_at"] is None
    assert res.json()["title"] == "Baseline CNN"

    res = client.patch(url, json={"due_date": "2026-03-01", "effort_hours": 25}, headers=student.headers)
    assert (res.json()["due_date"], res.json()["effort_hours"]) == ("2026-03-01", 25)


def test_patch_milestone_validation_and_access(
    client, session, student, other_student, project, make_project
):
    m2, _ = _milestones(session, project.id)
    url = f"/api/projects/{project.id}/milestones/{m2.id}"
    assert client.patch(url, json={"status": "finished"}, headers=student.headers).status_code == 422
    assert client.patch(url, json={"due_date": "2026-01-01"}, headers=student.headers).status_code == 422
    assert client.patch(url, json={"title": None}, headers=student.headers).status_code == 422
    assert client.patch(url, json={"title": "   "}, headers=student.headers).status_code == 422
    assert client.patch(url, json={"status": "done"}, headers=other_student.headers).status_code == 404

    other = make_project(other_student, "Other")
    foreign, _ = _milestones(session, other.id)
    bad = f"/api/projects/{project.id}/milestones/{foreign.id}"
    assert client.patch(bad, json={"status": "done"}, headers=student.headers).status_code == 404


def test_plan_ics_download(client, session, student, other_student, project):
    _milestones(session, project.id)
    res = client.get(f"/api/projects/{project.id}/plan.ics", headers=student.headers)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/calendar")
    assert 'filename="crop-disease-detection-plan.ics"' in res.headers["content-disposition"]
    text = res.text
    assert text.startswith("BEGIN:VCALENDAR\r\n")
    assert text.count("BEGIN:VEVENT") == 2
    assert text.index("SUMMARY:M1: Data") < text.index("SUMMARY:M2: Baseline")
    assert (
        client.get(f"/api/projects/{project.id}/plan.ics", headers=other_student.headers).status_code == 404
    )


def test_plan_ics_without_milestones_is_valid(client, student, project):
    res = client.get(f"/api/projects/{project.id}/plan.ics", headers=student.headers)
    assert res.status_code == 200
    assert "BEGIN:VEVENT" not in res.text
    assert res.text.endswith("END:VCALENDAR\r\n")
