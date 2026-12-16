import json

from sqlmodel import Session, func, select

from app.api import insights
from app.config import get_settings
from app.db import engine
from app.ml.models import Embedding
from app.ml.novelty import novelty_from_sims
from app.ml.settings import get_ml_settings
from app.ml.similar import refresh_project_vectors, shared_terms, similar_pairs
from app.models import Paper


def _embeddings(owner_type: str | None = None) -> int:
    with Session(engine) as db:
        query = select(func.count()).select_from(Embedding)
        if owner_type:
            query = query.where(Embedding.owner_type == owner_type)
        return db.exec(query).one()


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
    assert similar_pairs(session, threshold=0.8) == {"pairs": [], "compared": 0, "pending": 3}
    assert refresh_project_vectors() == 3  # the background step indexes them
    result = similar_pairs(session, threshold=0.8)
    assert result["compared"] == 3 and result["pending"] == 0
    pairs = result["pairs"]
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
    refresh_project_vectors()  # what creating the projects through the API schedules
    body = client.get(f"/api/projects/{mine.id}/insights", headers=student.headers).json()
    assert body["novelty"]["compared_with"] == 1 and body["novelty"]["band"] in ("Low", "Medium", "High")
    assert body["nearest_works"][0]["title"] == "Plant leaf disease detection with CNNs"
    # a count only: no titles, ids or similarity values another team's idea could be probed with
    assert body["similar_projects"] == {"threshold": get_ml_settings().similar_threshold, "count": 1}
    staff = client.get(f"/api/projects/{mine.id}/insights", headers=faculty.headers).json()
    assert staff["similar_projects"]["projects"][0]["id"] == theirs.id
    assert "leaf" in staff["similar_projects"]["projects"][0]["shared_terms"]
    assert client.get(f"/api/projects/{theirs.id}/insights", headers=student.headers).status_code == 404


def test_insights_without_papers_report_unknown(client, project, student):
    body = client.get(f"/api/projects/{project.id}/insights", headers=student.headers).json()
    assert body["novelty"]["band"] == "Unknown" and body["nearest_works"] == []


def test_faculty_similar_projects_is_staff_only(client, make_project, student, other_student, faculty):
    make_project(student, title="Toxic comments", idea="Detect toxic comments in online forums.")
    make_project(other_student, title="Toxic comments", idea="Detect toxic comments in online forums.")
    assert client.get("/api/faculty/similar-projects", headers=student.headers).status_code == 403
    first = client.get("/api/faculty/similar-projects", headers=faculty.headers).json()
    assert first["pairs"] == [] and first["pending"] == 2  # not indexed yet; the response schedules it
    body = client.get("/api/faculty/similar-projects", headers=faculty.headers).json()
    assert len(body["pairs"]) == 1 and body["pairs"][0]["a"]["owner"] == "Alice" and body["pending"] == 0
    assert "owner_id" not in body["pairs"][0]["a"]


def test_faculty_similar_projects_is_bounded(client, make_project, student, faculty, monkeypatch):
    for i in range(3):
        make_project(student, title=f"Toxic comments {i}", idea="Detect toxic comments in online forums.")
    monkeypatch.setattr(get_settings(), "ml_similar_max_projects", 2)
    refresh_project_vectors()
    body = client.get("/api/faculty/similar-projects", headers=faculty.headers).json()
    assert body["compared"] == 2 and len(body["pairs"]) == 1


def test_insights_get_writes_nothing_and_schedules_a_refresh(client, project, student, monkeypatch):
    scheduled = []
    monkeypatch.setattr(insights, "refresh_project_ml", scheduled.append, raising=False)
    body = client.get(f"/api/projects/{project.id}/insights", headers=student.headers).json()
    assert body["novelty"]["band"] == "Unknown"
    assert _embeddings() == 0 and scheduled == [project.id]


def test_insights_background_refresh_stores_the_vectors(client, project, student):
    client.get(f"/api/projects/{project.id}/insights", headers=student.headers)
    assert _embeddings("project") == 1
    client.get(f"/api/projects/{project.id}/insights", headers=student.headers)
    assert _embeddings("project") == 1


def test_creating_a_project_indexes_it_for_similarity(client, student):
    body = {
        "title": "Toxic comments",
        "idea": "Detect toxic comments.",
        "start_date": "2026-01-05",
        "deadline": "2026-05-01",
    }
    assert client.post("/api/projects", json=body, headers=student.headers).status_code == 201
    assert _embeddings("project") == 1


def test_insights_503_does_not_leak_the_error(client, project, student, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("model file /opt/models/secret-path is corrupt")

    monkeypatch.setattr(insights, "project_novelty", broken)
    response = client.get(f"/api/projects/{project.id}/insights", headers=student.headers)
    assert response.status_code == 503 and "secret-path" not in response.text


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


def test_faculty_similar_projects_survives_repeated_cache_hits(
    client, make_project, student, other_student, faculty
):
    make_project(student, title="Toxic comments", idea="Detect toxic comments in online forums.")
    make_project(other_student, title="Toxic comments", idea="Detect toxic comments in online forums.")
    client.get("/api/faculty/similar-projects", headers=faculty.headers)  # schedules indexing
    for _ in range(3):  # first computes the pairs, the next two are cache hits
        response = client.get("/api/faculty/similar-projects", headers=faculty.headers)
        assert response.status_code == 200
        assert response.json()["pairs"][0]["a"]["owner"] == "Alice"


def test_novelty_calibration_comes_from_the_shipped_evaluation():
    import json

    from app.api.insights import EVALS_LATEST, novelty_calibration

    ideas = json.loads(EVALS_LATEST.read_text(encoding="utf-8"))["novelty"]["ideas"]
    assert novelty_calibration() == {"ideas": ideas}
