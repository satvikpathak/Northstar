from app.models import DatasetCandidate, Paper


def _seed(session, project_id):
    rows = [
        DatasetCandidate(
            project_id=project_id, source="huggingface", name="Low fit", url="https://hf.co/a", fit_score=40
        ),
        DatasetCandidate(
            project_id=project_id, source="kaggle", name="High fit", url="https://kaggle.com/b", fit_score=90
        ),
        Paper(project_id=project_id, title="Older", url="https://doi.org/1", year=2016),
        Paper(project_id=project_id, title="Undated", url="https://doi.org/2"),
        Paper(project_id=project_id, title="Newer", url="https://doi.org/3", year=2023),
    ]
    session.add_all(rows)
    session.commit()
    return rows


def test_datasets_listed_by_fit_and_status_changes(client, session, student, project):
    low, high, *_ = _seed(session, project.id)
    url = f"/api/projects/{project.id}/datasets"
    res = client.get(url, headers=student.headers)
    assert res.status_code == 200
    assert [d["name"] for d in res.json()] == ["High fit", "Low fit"]

    res = client.patch(f"{url}/{high.id}", json={"status": "shortlisted"}, headers=student.headers)
    assert res.status_code == 200
    assert res.json()["status"] == "shortlisted"
    assert [d["name"] for d in client.get(f"{url}?status=shortlisted", headers=student.headers).json()] == [
        "High fit"
    ]
    assert (
        client.patch(f"{url}/{high.id}", json={"status": "loved"}, headers=student.headers).status_code == 422
    )

    assert client.delete(f"{url}/{low.id}", headers=student.headers).status_code == 204
    assert client.delete(f"{url}/{low.id}", headers=student.headers).status_code == 404


def test_papers_list_and_delete(client, session, student, project):
    rows = _seed(session, project.id)
    url = f"/api/projects/{project.id}/papers"
    assert [p["title"] for p in client.get(url, headers=student.headers).json()] == [
        "Newer",
        "Older",
        "Undated",
    ]
    assert client.delete(f"{url}/{rows[2].id}", headers=student.headers).status_code == 204
    assert len(client.get(url, headers=student.headers).json()) == 2


def test_dataset_and_paper_access_control(client, session, student, other_student, project, make_project):
    other = make_project(other_student, "Other")
    foreign_ds, _, foreign_paper, *_ = _seed(session, other.id)
    base = f"/api/projects/{project.id}"
    # Rows of another project cannot be reached through a project the student can see.
    assert (
        client.patch(
            f"{base}/datasets/{foreign_ds.id}", json={"status": "rejected"}, headers=student.headers
        ).status_code
        == 404
    )
    assert client.delete(f"{base}/papers/{foreign_paper.id}", headers=student.headers).status_code == 404
    # And another team's project itself is hidden.
    assert client.get(f"/api/projects/{other.id}/datasets", headers=student.headers).status_code == 404
    assert client.get(f"/api/projects/{other.id}/papers", headers=student.headers).status_code == 404
