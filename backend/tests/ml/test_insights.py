import json

from app.api import insights
from app.ml.novelty import novelty_from_sims
from app.ml.settings import get_ml_settings
from app.ml.similar import shared_terms, similar_pairs
from app.models import Paper


def test_novelty_bands_follow_thresholds():
    s = get_ml_settings()
    assert novelty_from_sims([], s)["band"] == "Unknown"
    low = novelty_from_sims([0.95, 0.9, 0.85], s)
    assert low["band"] == "Low" and low["closeness"] >= s.novelty_low_at
    high = novelty_from_sims([0.5, 0.4], s)
    assert high["band"] == "High" and high["score"] == round(100 * (1 - (0.5 + 0.45) / 2))
    mid = (s.novelty_low_at + s.novelty_high_below) / 2
    assert novelty_from_sims([mid, mid, mid], s)["band"] == "Medium"


def test_similar_pairs_flags_near_duplicates_only(session, make_project, student, other_student):
    a = make_project(
        student, title="Leaf disease detection", idea="Detect plant leaf diseases from photos with a CNN."
    )
    b = make_project(
        other_student,
        title="Leaf disease detection",
        idea="Detect plant leaf diseases from photos with a CNN model.",
    )
    make_project(other_student, title="Stock forecasting", idea="Forecast stock prices with an LSTM.")
    pairs = similar_pairs(session, threshold=0.8)
    assert [(p["a"]["id"], p["b"]["id"]) for p in pairs] == [(a.id, b.id)]
    assert "leaf" in pairs[0]["shared_terms"] and pairs[0]["similarity"] >= 0.8
    assert shared_terms("plant leaf", "stock") == []


def test_insights_hide_other_teams_from_students(
    client, session, make_project, student, other_student, faculty
):
    idea = "Detect plant leaf diseases from smartphone photos with a convolutional network."
    mine = make_project(student, title="Leaf disease", idea=idea)
    theirs = make_project(other_student, title="Leaf disease", idea=idea)
    session.add(
        Paper(
            project_id=mine.id,
            title="Plant leaf disease detection with CNNs",
            url="https://x.test/p",
            summary="Convolutional networks detect leaf diseases from photos.",
        )
    )
    session.commit()
    body = client.get(f"/api/projects/{mine.id}/insights", headers=student.headers).json()
    assert body["novelty"]["compared_with"] == 1 and body["novelty"]["band"] in ("Low", "Medium", "High")
    assert body["nearest_works"][0]["title"] == "Plant leaf disease detection with CNNs"
    assert body["similar_projects"]["count"] == 1 and "projects" not in body["similar_projects"]
    staff = client.get(f"/api/projects/{mine.id}/insights", headers=faculty.headers).json()
    assert staff["similar_projects"]["projects"][0]["id"] == theirs.id
    assert client.get(f"/api/projects/{theirs.id}/insights", headers=student.headers).status_code == 404


def test_insights_without_papers_report_unknown(client, project, student):
    body = client.get(f"/api/projects/{project.id}/insights", headers=student.headers).json()
    assert body["novelty"]["band"] == "Unknown" and body["nearest_works"] == []


def test_faculty_similar_projects_is_staff_only(client, make_project, student, other_student, faculty):
    make_project(student, title="Toxic comments", idea="Detect toxic comments in online forums.")
    make_project(other_student, title="Toxic comments", idea="Detect toxic comments in online forums.")
    assert client.get("/api/faculty/similar-projects", headers=student.headers).status_code == 403
    body = client.get("/api/faculty/similar-projects", headers=faculty.headers).json()
    assert len(body["pairs"]) == 1 and body["pairs"][0]["a"]["owner"] == "Alice"
    assert "owner_id" not in body["pairs"][0]["a"]


def test_project_scores_endpoint(client, project, student):
    body = client.get(f"/api/projects/{project.id}/ml/scores", headers=student.headers).json()
    assert body["datasets"] == {} and set(body["weights"]) == {"semantic", "bm25", "prior"}


def test_evals_latest(client, student, tmp_path, monkeypatch):
    monkeypatch.setattr(insights, "EVALS_LATEST", tmp_path / "missing.json")
    assert client.get("/api/evals/latest", headers=student.headers).json()["available"] is False
    path = tmp_path / "latest.json"
    path.write_text(json.dumps({"generated_at": "2026-12-16", "reranker": {}}))
    monkeypatch.setattr(insights, "EVALS_LATEST", path)
    body = client.get("/api/evals/latest", headers=student.headers).json()
    assert body["available"] is True and body["generated_at"] == "2026-12-16"
    assert {"name": "evidence_top_k", "env": "ML_EVIDENCE_TOP_K"}.items() <= next(
        p for p in body["parameters"] if p["name"] == "evidence_top_k"
    ).items()
    assert client.get("/api/evals/latest").status_code == 401
