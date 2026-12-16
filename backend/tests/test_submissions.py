from datetime import date
from pathlib import Path

from app.config import get_settings
from app.models import Milestone, Review, Submission
from tests.pdf_utils import make_pdf


def _post(client, project, actor, data, files=None):
    return client.post(
        f"/api/projects/{project.id}/submissions", data=data, files=files, headers=actor.headers
    )


def test_pdf_submission_is_stored_and_extracted(client, session, student, project):
    pdf = make_pdf(["Midterm report", "Baseline accuracy 0.82"])
    res = _post(
        client,
        project,
        student,
        {"kind": "pdf", "stage": "midterm"},
        files={"file": ("Midterm Report.pdf", pdf, "application/pdf")},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["title"] == "Midterm Report"
    assert body["has_file"] is True
    assert body["stage"] == "midterm"
    assert "[page 2]\nBaseline accuracy 0.82" in body["text"]
    assert body["created_by"] == student.id

    stored = Path(session.get(Submission, body["id"]).file_path)
    assert stored.parent == Path(get_settings().upload_dir) / str(project.id)
    assert stored.suffix == ".pdf"
    assert stored.read_bytes() == pdf


def test_pdf_submission_rejects_wrong_type_bad_content_and_size(client, student, project, monkeypatch):
    def files(data, content_type="application/pdf"):
        return {"file": ("r.pdf", data, content_type)}

    assert _post(client, project, student, {"kind": "pdf"}).status_code == 422  # no file
    wrong_type = _post(client, project, student, {"kind": "pdf"}, files(make_pdf(["x"]), "text/plain"))
    assert wrong_type.status_code == 415
    octet = _post(
        client, project, student, {"kind": "pdf"}, files(make_pdf(["x"]), "application/octet-stream")
    )
    assert octet.status_code == 201  # generic type is fine when the bytes are a PDF
    _stored(project).unlink()  # keep the "nothing left on disk" check below meaningful
    not_pdf = _post(client, project, student, {"kind": "pdf"}, files(b"hello, I am a text file"))
    assert not_pdf.status_code == 415
    corrupt = _post(client, project, student, {"kind": "pdf"}, files(b"%PDF-1.4 broken"))
    assert corrupt.status_code == 422

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = b"%PDF-1.4\n" + b"0" * (1024 * 1024)
    assert _post(client, project, student, {"kind": "pdf"}, files(big)).status_code == 413

    # Nothing rejected was left on disk.
    upload_dir = Path(get_settings().upload_dir) / str(project.id)
    assert not upload_dir.exists() or list(upload_dir.iterdir()) == []


def _stored(project):
    return next((Path(get_settings().upload_dir) / str(project.id)).iterdir())


def test_github_submission_validates_repo_url(client, student, project):
    ok = _post(client, project, student, {"kind": "github", "url": "https://github.com/team/leaf-doctor.git"})
    assert ok.status_code == 201
    assert ok.json()["url"] == "https://github.com/team/leaf-doctor"
    assert ok.json()["title"] == "team/leaf-doctor"
    for bad in ("https://gitlab.com/team/repo", "https://github.com/team", "github.com/team/repo", ""):
        assert _post(client, project, student, {"kind": "github", "url": bad}).status_code == 422, bad


def test_text_and_url_submissions(client, student, project):
    text = _post(
        client, project, student, {"kind": "text", "text": "  We trained a CNN.  ", "title": "Week 6"}
    )
    assert text.status_code == 201
    assert (text.json()["text"], text.json()["title"]) == ("We trained a CNN.", "Week 6")
    assert _post(client, project, student, {"kind": "text", "text": "   "}).status_code == 422

    link = _post(client, project, student, {"kind": "url", "url": "https://docs.google.com/document/d/abc"})
    assert link.status_code == 201
    assert _post(client, project, student, {"kind": "url", "url": "ftp://x.org/a"}).status_code == 422

    assert _post(client, project, student, {"kind": "video"}).status_code == 422
    assert (
        _post(client, project, student, {"kind": "text", "text": "x", "stage": "week-2"}).status_code == 422
    )
    attached = _post(
        client,
        project,
        student,
        {"kind": "text", "text": "x"},
        files={"file": ("a.pdf", make_pdf(["a"]), "application/pdf")},
    )
    assert attached.status_code == 422


def test_submission_milestone_must_belong_to_project(
    client, session, student, other_student, project, make_project
):
    other = make_project(other_student, "Other")
    foreign = Milestone(
        project_id=other.id, key="M1", title="x", start_date=date(2026, 1, 1), due_date=date(2026, 1, 2)
    )
    own = Milestone(
        project_id=project.id, key="M1", title="x", start_date=date(2026, 1, 1), due_date=date(2026, 1, 2)
    )
    session.add_all([foreign, own])
    session.commit()
    data = {"kind": "text", "text": "progress"}
    assert _post(client, project, student, data | {"milestone_id": str(foreign.id)}).status_code == 422
    res = _post(client, project, student, data | {"milestone_id": str(own.id)})
    assert res.json()["milestone_id"] == own.id
    assert _post(client, project, student, data | {"milestone_id": ""}).json()["milestone_id"] is None


def test_list_and_get_submissions(client, student, other_student, project):
    for i in range(2):
        _post(client, project, student, {"kind": "text", "text": f"update {i} " + "y" * 600})
    url = f"/api/projects/{project.id}/submissions"
    rows = client.get(url, headers=student.headers).json()
    assert len(rows) == 2
    assert rows[0]["text_preview"].startswith("update 1")  # newest first
    assert len(rows[0]["text_preview"]) == 500
    assert "text" not in rows[0]
    one = client.get(f"{url}/{rows[0]['id']}", headers=student.headers).json()
    assert one["text_chars"] == len(one["text"]) > 500

    assert client.get(url, headers=other_student.headers).status_code == 404
    assert _post(client, project, other_student, {"kind": "text", "text": "x"}).status_code == 404


def test_reviews_list_and_get(client, session, student, other_student, faculty, project):
    sub = Submission(project_id=project.id, kind="text", text="report")
    session.add(sub)
    session.commit()
    older = Review(
        project_id=project.id,
        submission_id=sub.id,
        checklist_id=1,
        status="done",
        overall_score=61.5,
        items=[{"item_id": "cap-problem-statement", "status": "met", "score": 1.0}],
    )
    session.add(older)
    session.commit()
    newer = Review(project_id=project.id, submission_id=sub.id, checklist_id=1, status="running")
    session.add(newer)
    session.commit()

    res = client.get(f"/api/projects/{project.id}/reviews", headers=student.headers)
    assert res.status_code == 200
    assert [r["id"] for r in res.json()] == [newer.id, older.id]

    one = client.get(f"/api/reviews/{older.id}", headers=student.headers)
    assert one.status_code == 200
    assert one.json()["overall_score"] == 61.5
    assert one.json()["items"][0]["status"] == "met"
    assert client.get(f"/api/reviews/{older.id}", headers=faculty.headers).status_code == 200
    assert client.get(f"/api/reviews/{older.id}", headers=other_student.headers).status_code == 404
    assert client.get("/api/reviews/999", headers=student.headers).status_code == 404

    # The project detail shows the newest finished review, not the running one.
    detail = client.get(f"/api/projects/{project.id}", headers=student.headers).json()
    assert detail["latest_review"]["id"] == older.id
