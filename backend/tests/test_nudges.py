from datetime import UTC, datetime, timedelta

from app.models import Health, Nudge


def test_list_and_mark_nudges(client, session, student, project, make_project, other_student):
    now = datetime.now(UTC)
    old = Nudge(
        project_id=project.id, title="Old", created_at=now - timedelta(days=7), health=Health.on_track
    )
    new = Nudge(
        project_id=project.id, title="New", created_at=now, health=Health.at_risk, data={"lag_days": 4}
    )
    elsewhere = make_project(other_student, "Other")
    foreign = Nudge(project_id=elsewhere.id, title="Not yours")
    session.add_all([old, new, foreign])
    session.commit()

    url = f"/api/projects/{project.id}/nudges"
    res = client.get(url, headers=student.headers)
    assert res.status_code == 200
    assert [n["title"] for n in res.json()] == ["New", "Old"]
    assert res.json()[0]["health"] == "at_risk"
    assert res.json()[0]["data"] == {"lag_days": 4}

    res = client.patch(f"{url}/{new.id}", json={"read": True}, headers=student.headers)
    assert res.status_code == 200
    assert res.json()["read"] is True
    assert [n["title"] for n in client.get(f"{url}?unread=true", headers=student.headers).json()] == ["Old"]

    # A nudge from another project cannot be reached through this one.
    assert (
        client.patch(f"{url}/{foreign.id}", json={"read": True}, headers=student.headers).status_code == 404
    )
    assert client.patch(f"{url}/{old.id}", json={"read": "maybe"}, headers=student.headers).status_code == 422
    assert client.get(url, headers=other_student.headers).status_code == 404
