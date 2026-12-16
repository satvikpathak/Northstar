import numpy as np

from app.ml.bm25 import BM25, normalise
from app.ml.encoder import HashEncoder, get_encoder
from app.ml.store import cosine_top_k
from app.ml.text import stem, tokenize


def test_tokenize_drops_stopwords_and_stems_plurals():
    assert tokenize("The datasets of leaf diseases are labelled") == ["dataset", "leaf", "disease", "labell"]
    assert stem("class") == "class" and stem("studies") == "study" and stem("bus") == "bus"


def test_bm25_prefers_documents_with_rare_query_terms():
    corpus = [tokenize(t) for t in ("plant leaf disease photos", "stock price series", "leaf shapes")]
    scores = BM25(corpus).scores(tokenize("leaf disease"))
    assert scores[0] > scores[2] > scores[1] == 0
    assert normalise(scores)[0] == 1.0 and normalise([0.0, 0.0]) == [0.0, 0.0]


def test_hash_encoder_is_deterministic_and_unit_length():
    enc = HashEncoder()
    a = enc.encode(["plant leaf disease detection", "plant leaf disease detection", "stock prices"])
    assert a.shape == (3, 384) and a.dtype == np.float32
    assert np.allclose(np.linalg.norm(a, axis=1), 1.0)
    assert np.allclose(a[0], a[1]) and float(a[0] @ a[2]) < 0.2
    assert enc.encode([]).shape == (0, 384)


def test_suite_uses_the_hash_encoder_by_default():
    assert get_encoder().name == "hash-384"


def test_cosine_top_k_orders_by_similarity():
    matrix = np.eye(4, dtype=np.float32)
    query = np.array([0.1, 0.9, 0.3, 0.0], dtype=np.float32)
    assert [i for i, _ in cosine_top_k(query, matrix, 2)] == [1, 2]
    assert cosine_top_k(query, np.zeros((0, 4), np.float32), 3) == []


def test_real_model_ranks_paraphrases_above_unrelated_text(real_encoder):
    vectors = real_encoder.encode(
        [
            "Detect crop diseases from photos of plant leaves",
            "A convolutional network classifies leaf images by disease",
            "Forecasting stock market prices with recurrent networks",
        ]
    )
    assert vectors.shape == (3, 384)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5)
    assert float(vectors[0] @ vectors[1]) > float(vectors[0] @ vectors[2]) + 0.1
