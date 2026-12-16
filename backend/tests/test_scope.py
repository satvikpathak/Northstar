from sqlmodel import select

from app.models import Project, ProjectStatus, ScopeVersion

SCOPE = {
    "problem_statement": "Farmers lose yield because leaf diseases are spotted late.",
    "objectives": ["Classify 38 disease classes", "  ", "Run on a phone"],
    "in_scope": ["Tomato and potato leaves"],
    "out_of_scope": ["Drone imagery"],
    "deliverables": ["Model", "App"],
    "success_metrics": ["Macro-F1 >= 0.9"],
    "risks": [{"risk": "Lab images differ from field photos", "likelihood": "High", "impact": "moderate"}],
    "feasibility_score": 80,
    "feasibility_notes": "Public data exists.",
}


def test_user_scope_edit_creates_accepted_version(client, session, student, project):
    url = f"/api/projects/{project.id}/scope"
    first = client.post(url, json=SCOPE, headers=student.headers)
    assert first.status_code == 201, first.text
    body = first.json()
    assert (body["version"], body["created_by"], body["accepted"]) == (1, "user", True)
    assert body["objectives"] == ["Classify 38 disease classes", "Run on a phone"]  # blanks dropped
    assert body["risks"][0] == {
        "risk": "Lab images differ from field photos",
        "likelihood": "high",
        "impact": "medium",
        "mitigation": "",
    }

    second = client.post(
        url, json=SCOPE | {"problem_statement": "Sharper statement"}, headers=student.headers
    )
    assert second.json()["version"] == 2

    versions = client.get(url, headers=student.headers).json()
    assert [(v["version"], v["accepted"]) for v in versions] == [(2, True), (1, False)]
    session.expire_all()
    assert session.get(Project, project.id).status == ProjectStatus.scoped


def test_accept_older_version(client, session, student, project):
    url = f"/api/projects/{project.id}/scope"
    v1 = client.post(url, json=SCOPE, headers=student.headers).json()
    client.post(url, json=SCOPE | {"problem_statement": "v2"}, headers=student.headers)
    res = client.post(f"{url}/{v1['id']}/accept", headers=student.headers)
    assert res.status_code == 200
    assert res.json()["accepted"] is True
    accepted = session.exec(select(ScopeVersion).where(ScopeVersion.accepted)).all()
    assert [s.version for s in accepted] == [1]
    detail = client.get(f"/api/projects/{project.id}", headers=student.headers).json()
    assert detail["scope"]["version"] == 1


def test_scope_does_not_move_status_backwards(client, session, student, project):
    db_project = session.get(Project, project.id)
    db_project.status = ProjectStatus.in_progress
    session.add(db_project)
    session.commit()
    client.post(f"/api/projects/{project.id}/scope", json=SCOPE, headers=student.headers)
    session.expire_all()
    assert session.get(Project, project.id).status == ProjectStatus.in_progress


def test_scope_validation_and_access(client, student, other_student, project, make_project):
    url = f"/api/projects/{project.id}/scope"
    assert (
        client.post(url, json=SCOPE | {"problem_statement": " "}, headers=student.headers).status_code == 422
    )
    assert (
        client.post(url, json=SCOPE | {"feasibility_score": 140}, headers=student.headers).status_code == 422
    )
    bad_risk = SCOPE | {"risks": [{"risk": "x", "likelihood": "certain"}]}
    assert client.post(url, json=bad_risk, headers=student.headers).status_code == 422
    assert client.get(url, headers=other_student.headers).status_code == 404
    assert client.post(url, json=SCOPE, headers=other_student.headers).status_code == 404

    other = make_project(other_student, "Other")
    foreign = client.post(f"/api/projects/{other.id}/scope", json=SCOPE, headers=other_student.headers).json()
    assert client.post(f"{url}/{foreign['id']}/accept", headers=student.headers).status_code == 404
