import numpy as np

from app.ml.chunking import chunk_text
from app.ml.encoder import get_encoder
from app.ml.evidence import build_index, search
from app.ml.prior import classify, item_keywords, label_for

REPORT = """[page 1]
1. Introduction
We classify plant leaf diseases from smartphone photos.
[page 2]
2. Dataset
We use the PlantVillage dataset with 54,000 labelled leaf images under a CC0 licence.
[page 3]
3. Results
The ResNet-18 model reaches 96 percent accuracy and beats the logistic regression baseline.
"""


def _index(text, words=300, overlap=50):
    chunks = chunk_text(text, words, overlap)
    return build_index(chunks, get_encoder().encode([c.text for c in chunks]))


def test_chunks_keep_pages_sections_and_overlap():
    chunks = chunk_text(REPORT, chunk_words=12, overlap_words=4)
    assert chunks[0].page_start == 1 and chunks[0].section == "1. Introduction"
    assert chunks[-1].page_end == 3
    assert chunks[1].start_word == 8  # step = 12 - 4
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert first[-4:] == second[:4]
    assert chunk_text("") == [] and chunk_text("just text")[0].label() == "[page 1]"
    assert chunk_text("[page 2]\nhello\n[page 3]\nworld", 1, 0)[1].label() == "[page 3]"


def test_search_returns_the_passage_with_the_evidence():
    index = _index(REPORT, words=15, overlap=3)
    hits = search(index, "which dataset and licence", top_k=2)
    assert "PlantVillage" in hits[0]["text"] and hits[0]["page_start"] == 2
    assert hits[0]["rank"] == 1 and len(hits) == 2
    assert search(build_index([], np.zeros((0, 384), np.float32)), "x") == []


def test_prior_labels_items_by_signal():
    index = _index(REPORT, words=15, overlap=3)
    items = [
        {"id": "data", "title": "Dataset documented", "description": "PlantVillage leaf images licence"},
        {
            "id": "ethics",
            "title": "Ethics review",
            "description": "Consent forms approved by an ethics board",
        },
    ]
    rows = {r["item_id"]: r for r in classify(items, index)}
    assert rows["data"]["signal"] > rows["ethics"]["signal"]
    assert rows["ethics"]["label"] == "likely_missing"
    assert "consent" in rows["ethics"]["keywords_missing"]
    assert label_for(0.9, 0.6, 0.4) == "likely_met" and label_for(0.5, 0.6, 0.4) == "unclear"
    assert "team" not in item_keywords({"title": "Team plan", "description": "the team has a plan"})


def test_retrieval_parameters_are_read_from_config_at_call_time(monkeypatch):
    from app.config import get_settings

    texts = [
        "the dataset licence is cc by 4.0",
        "we trained a resnet baseline",
        "results table with accuracy",
    ]
    vecs = np.eye(3, 384, dtype=np.float32)
    index = build_index([chunk_text(t, 300, 50)[0] for t in texts], vecs)
    assert len(search(index, "dataset licence")) == 3  # default ML_EVIDENCE_TOP_K = 3
    monkeypatch.setattr(get_settings(), "ml_evidence_top_k", 1)
    assert len(search(index, "dataset licence")) == 1  # changed without a restart or re-import
    monkeypatch.setattr(get_settings(), "ml_evidence_top_k", 3)
    monkeypatch.setattr(get_settings(), "ml_evidence_min_score", 0.99)
    assert search(index, "dataset licence") == []


def test_ml_parameters_list_every_config_field():
    from app.config import Settings
    from app.ml.settings import get_ml_settings, ml_parameters

    params = {p["name"]: p for p in ml_parameters()}
    assert set(params) == {n.removeprefix("ml_") for n in Settings.model_fields if n.startswith("ml_")}
    assert params["evidence_top_k"]["env"] == "ML_EVIDENCE_TOP_K" and params["evidence_top_k"]["description"]
    assert all(p["description"] for p in params.values())
    assert params["chunk_words"]["value"] == get_ml_settings().chunk_words


def test_prior_signal_variants(monkeypatch):
    from app.config import get_settings
    from app.ml.prior import classify

    index = _index("Our dataset is the IMDB movie review corpus with 50,000 labelled reviews.", 40, 10)
    item = {"id": "data", "title": "Dataset", "description": "Named dataset", "evidence": "dataset with link"}
    for variant, key in (("coverage", "coverage"), ("similarity", "similarity")):
        monkeypatch.setattr(get_settings(), "ml_prior_signal", variant, raising=False)
        row = classify([item], index)[0]
        assert row["signal"] == row[key] and row["variant"] == variant
    monkeypatch.setattr(get_settings(), "ml_prior_signal", "combined", raising=False)
    row = classify([item], index)[0]
    assert abs(row["signal"] - (0.5 * row["similarity"] + 0.5 * row["coverage"])) < 1e-3
