"""Fit scores must follow their inputs: the project text (idea, accepted scope), the candidate set and the
reranker settings. Each stored score carries a fingerprint of those inputs; reads detect a mismatch and a
background step recomputes."""

from sqlmodel import select

from app.config import get_settings
from app.ml.models import MLScore
from app.ml.service import project_text, rescore_project, scores_stale
from app.models import DatasetCandidate, ScopeVersion
from app.services.proposals import mark_scope_accepted


def _datasets(session, project):
    rows = [
        DatasetCandidate(
            project_id=project.id, source="web", name=name, url=f"https://x.test/{i}", description=desc
        )
        for i, (name, desc) in enumerate(
            [("PlantVillage", "Leaf photos of plant diseases"), ("Stocks", "Daily stock prices")]
        )
    ]
    session.add_all(rows)
    session.commit()
    return rows


def _scope(session, project, version, problem, accept=True):
    scope = ScopeVersion(project_id=project.id, version=version, problem_statement=problem)
    session.add(scope)
    session.flush()
    if accept:
        mark_scope_accepted(session, project, scope)
    session.commit()
    return scope


def test_rescoring_stores_a_fingerprint_and_each_input_change_makes_scores_stale(
    session, project, monkeypatch
):
    _datasets(session, project)
    assert scores_stale(session, project)  # never scored
    rescore_project(session, project)
    assert not scores_stale(session, project)
    assert all(r.fingerprint for r in session.exec(select(MLScore)))

    project.idea = "Forecast stock prices from news."  # idea change
    session.add(project)
    session.commit()
    assert scores_stale(session, project)
    rescore_project(session, project)

    _scope(session, project, 1, "Predict daily stock returns.")  # accepted scope change
    assert scores_stale(session, project)
    rescore_project(session, project)

    monkeypatch.setattr(get_settings(), "ml_w_semantic", 0.5)  # weight change
    assert scores_stale(session, project)


def test_reading_stale_scores_recomputes_them_in_the_background(client, session, project, student):
    leaf, stocks = _datasets(session, project)
    rescore_project(session, project)
    before = {d.id: d.fit_score for d in session.exec(select(DatasetCandidate))}
    project.idea = "Forecast daily stock prices from market data."
    session.add(project)
    session.commit()
    body = client.get(f"/api/projects/{project.id}/ml/scores", headers=student.headers).json()
    assert body["stale"] is True
    session.expire_all()
    after = {d.id: d.fit_score for d in session.exec(select(DatasetCandidate))}
    assert after[stocks.id] > before[stocks.id]  # the background step re-ranked for the new idea
    body = client.get(f"/api/projects/{project.id}/ml/scores", headers=student.headers).json()
    assert body["stale"] is False


def test_deleting_a_candidate_rescores_the_rest(client, session, project, student):
    leaf, stocks = _datasets(session, project)
    rescore_project(session, project)
    assert (
        client.delete(f"/api/projects/{project.id}/datasets/{leaf.id}", headers=student.headers).status_code
        == 204
    )
    session.expire_all()
    assert not scores_stale(session, session.get(type(project), project.id))


def test_project_text_uses_the_accepted_scope_even_when_an_older_version_is_reaccepted(session, project):
    v1 = _scope(session, project, 1, "Detect leaf diseases on tomato plants.")
    _scope(session, project, 2, "Detect leaf diseases on any crop.")
    assert "any crop" in project_text(session, project)
    mark_scope_accepted(session, project, v1)
    session.commit()
    text = project_text(session, project)
    assert "tomato" in text and "any crop" not in text
    _scope(session, project, 3, "An unaccepted draft.", accept=False)
    assert "draft" not in project_text(session, project)


def test_upgrade_adds_the_fingerprint_column(session):
    from sqlalchemy import inspect, text

    from app.db import engine
    from app.ml.schema import upgrade_ml_tables

    session.rollback()
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE mlscore DROP COLUMN fingerprint"))
    assert upgrade_ml_tables(engine) == ["mlscore: fingerprint column"]
    assert "fingerprint" in {c["name"] for c in inspect(engine).get_columns("mlscore")}
