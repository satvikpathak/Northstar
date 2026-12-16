from sqlmodel import select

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


def test_fit_score_source_says_whether_the_ml_model_scored_it(client, session, student, project, monkeypatch):
    """No ML score (encoder down or rescore failed): the number is the agent's estimate; the API says so."""
    from app.ml import refresh, service
    from app.ml.models import MLScore

    for module in (service, refresh):  # every rescore fails, as when the encoder cannot load
        monkeypatch.setattr(module, "rescore_project", _boom)
    low, high, *_ = _seed(session, project.id)
    url = f"/api/projects/{project.id}"
    datasets = client.get(f"{url}/datasets", headers=student.headers).json()
    assert {d["score_source"] for d in datasets} == {"agent_estimate"}
    assert {p["score_source"] for p in client.get(f"{url}/papers", headers=student.headers).json()} == {None}
    detail = client.get(url, headers=student.headers).json()
    assert {d["score_source"] for d in detail["datasets"]} == {"agent_estimate"}
    patched = client.patch(
        f"{url}/datasets/{high.id}", json={"status": "shortlisted"}, headers=student.headers
    )
    assert patched.json()["score_source"] == "agent_estimate"

    monkeypatch.undo()
    assert service.safe_rescore(session, project, {})  # the model is up: ML replaces the estimates
    session.expire_all()
    datasets = client.get(f"{url}/datasets", headers=student.headers).json()
    assert {d["score_source"] for d in datasets} == {"ml"}
    assert {p["score_source"] for p in client.get(f"{url}/papers", headers=student.headers).json()} == {"ml"}
    detail = client.get(url, headers=student.headers).json()
    assert {d["score_source"] for d in detail["datasets"]} == {"ml"}

    # The agent saves a new estimate and the rescore is dropped: the old ML row no longer matches the number.
    row = session.get(DatasetCandidate, low.id)
    stored = session.exec(
        select(MLScore).where(MLScore.owner_type == "dataset", MLScore.owner_id == low.id)
    ).one()
    row.fit_score = (int(stored.components["fit_score"]) + 7) % 101
    session.add(row)
    session.commit()
    by_id = {d["id"]: d for d in client.get(f"{url}/datasets", headers=student.headers).json()}
    assert by_id[low.id]["score_source"] == "agent_estimate"
    assert by_id[high.id]["score_source"] == "ml"


def _boom(*args, **kwargs):
    raise RuntimeError("encoder not loaded")
