from datetime import date

import numpy as np
from sqlmodel import select

from app.ml.models import Embedding, MLScore
from app.ml.rerank import Candidate, licence_openness, popularity, rank, recency
from app.ml.service import rescore_project, score_breakdowns
from app.ml.settings import get_ml_settings
from app.ml.store import ChunkIn, ensure_chunks, ensure_items
from app.models import DatasetCandidate, Paper, Project, Submission


def test_ensure_items_caches_and_recomputes_only_changed_text(session, project, counting_encoder):
    pid = project.id
    d1, d2 = (DatasetCandidate(project_id=pid, source="web", name=n, url=f"https://x.test/{n}") for n in "ab")
    session.add_all([d1, d2])
    session.commit()
    a, b = d1.id, d2.id
    first = ensure_items(session, "dataset", [(a, "leaf images"), (b, "stock prices")], pid)
    assert counting_encoder.calls == [2]
    again = ensure_items(session, "dataset", [(a, "leaf images"), (b, "stock prices")], pid)
    assert counting_encoder.calls == [2] and np.allclose(first[a], again[a])
    changed = ensure_items(session, "dataset", [(a, "leaf images"), (b, "crypto prices")], pid)
    assert counting_encoder.calls == [2, 1] and not np.allclose(first[b], changed[b])
    rows = session.exec(select(Embedding).where(Embedding.owner_type == "dataset")).all()
    assert len(rows) == 2 and all(r.project_id == pid and r.dim == 384 for r in rows)


def test_ensure_chunks_replaces_all_chunks_when_text_changes(session, project, counting_encoder):
    sub = Submission(project_id=project.id, kind="text", title="r", text="a b c d e")
    session.add(sub)
    session.commit()
    sid, pid = sub.id, project.id
    rows = ensure_chunks(
        session, "submission", sid, pid, [ChunkIn("a b c", {"page_start": 1}), ChunkIn("d e")]
    )
    assert (
        [r.chunk_idx for r in rows] == [0, 1] and rows[0].text == "a b c" and rows[0].meta["page_start"] == 1
    )
    ensure_chunks(session, "submission", sid, pid, [ChunkIn("a b c", {"page_start": 1}), ChunkIn("d e")])
    assert counting_encoder.calls == [2]
    ensure_chunks(session, "submission", sid, pid, [ChunkIn("new text")])
    assert len(session.exec(select(Embedding).where(Embedding.owner_id == sid)).all()) == 1


def test_items_of_a_missing_owner_are_encoded_but_not_stored(session, project, counting_encoder):
    vectors = ensure_items(session, "dataset", [(999, "no such dataset")], project.id)
    assert vectors[999].shape == (384,) and session.exec(select(Embedding)).all() == []


def test_metadata_priors():
    assert licence_openness("cc0-1.0") == 1.0 and licence_openness("MIT") == 1.0
    assert licence_openness("cc-by-sa-4.0") == 0.8 and licence_openness("cc-by-nc-4.0") == 0.3
    assert licence_openness("other") == 0.5 and licence_openness("unknown") is None
    assert popularity(0, "dataset") == 0.0 and popularity(1_000_000, "dataset") == 1.0
    assert popularity(None, "paper") is None and 0 < popularity(100, "paper") < 1
    assert recency(2026, 2026) == 1.0 and recency(2000, 2026) == 0.0 and recency(None, 2026) is None


def test_rank_blends_components_and_prefers_the_relevant_candidate():
    settings = get_ml_settings()
    query = "plant leaf disease classification from photos"
    cands = [
        Candidate(
            1, "dataset", "Stock prices of tech companies", link_ok=True, licence="mit", popularity=10**6
        ),
        Candidate(2, "dataset", "Plant leaf disease photos with labels", link_ok=True, licence="cc-by-4.0"),
    ]
    vecs = np.array([[0.0, 1.0], [1.0, 0.0]], dtype=np.float32)
    out = rank(query, cands, np.array([0.9, 0.1], np.float32), vecs, 2026, settings)
    assert out[1]["score"] > out[0]["score"]
    assert out[1]["bm25"] == 1.0 and out[0]["bm25"] == 0.0
    assert out[0]["prior_parts"] == {"popularity": 1.0, "link": 1.0, "licence": 1.0}
    w = out[1]["weights"]
    expected = w["semantic"] * out[1]["semantic"] + w["bm25"] * out[1]["bm25"] + w["prior"] * out[1]["prior"]
    assert abs(out[1]["score"] - expected) < 1e-3 and out[1]["fit_score"] == round(100 * out[1]["score"])
    lexical_only = rank(query, cands, None, None, 2026, settings)
    assert lexical_only[1]["weights"]["semantic"] == 0.0


def test_rescore_project_sets_fit_score_and_keeps_breakdown(session, student):
    project = Project(
        owner_id=student.id,
        title="Leaf disease detection",
        idea="Detect plant leaf diseases from photos.",
        start_date=date(2026, 1, 5),
        deadline=date(2026, 5, 1),
    )
    session.add(project)
    session.commit()
    good = DatasetCandidate(
        project_id=project.id,
        source="huggingface",
        name="PlantVillage",
        url="https://x.test/a",
        description="Leaf disease photos of crops",
        license="cc0-1.0",
        link_ok=True,
        fit_score=10,
    )
    bad = DatasetCandidate(
        project_id=project.id,
        source="web",
        name="Stocks",
        url="https://x.test/b",
        description="Daily stock prices",
        fit_score=90,
    )
    paper = Paper(
        project_id=project.id,
        title="CNNs for plant disease detection",
        url="https://x.test/p",
        year=2022,
        cited_by=300,
        summary="Leaf disease detection with convolutional networks.",
    )
    session.add_all([good, bad, paper])
    session.commit()
    rescore_project(session, project, {("dataset", good.id): {"downloads": 5000, "llm_fit_score": 10}})
    session.refresh(good)
    session.refresh(bad)
    assert good.fit_score > bad.fit_score
    scores = score_breakdowns(session, project.id)
    assert scores["datasets"][str(good.id)]["inputs"] == {"downloads": 5000, "llm_fit_score": 10}
    assert scores["datasets"][str(good.id)]["prior_parts"]["popularity"] > 0
    assert str(paper.id) in scores["papers"]
    # Inputs survive a later rescore that does not repeat them.
    rescore_project(session, project)
    assert score_breakdowns(session, project.id)["datasets"][str(good.id)]["inputs"]["downloads"] == 5000


def test_deleting_an_item_deletes_its_embedding_and_score(session, student):
    project = Project(
        owner_id=student.id,
        title="t",
        idea="leaf disease",
        start_date=date(2026, 1, 5),
        deadline=date(2026, 5, 1),
    )
    session.add(project)
    session.commit()
    d = DatasetCandidate(project_id=project.id, source="web", name="Leaf", url="https://x.test/a")
    session.add(d)
    session.commit()
    rescore_project(session, project)
    assert session.exec(select(Embedding).where(Embedding.owner_type == "dataset")).all()
    session.delete(d)
    session.commit()
    assert session.exec(select(Embedding).where(Embedding.owner_type == "dataset")).all() == []
    assert session.exec(select(MLScore)).all() == []
