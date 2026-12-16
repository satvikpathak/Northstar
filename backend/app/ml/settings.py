"""Settings for the ML layer (environment variables prefixed with ML_, e.g. ML_EMBED_MODEL)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class MLSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="ML_", extra="ignore")

    # Embedding model. "fastembed" runs the ONNX model locally; "hash" is a deterministic feature-hashing
    # encoder with no model download, used by the test suite and as an offline fallback.
    encoder: str = "fastembed"
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_cache_dir: str | None = None  # the Docker image bakes the model into /opt/models
    embed_threads: int | None = None  # ONNX Runtime threads; None lets it choose
    embed_batch_size: int = 32

    # Hybrid reranker: final = w_semantic * semantic + w_lexical * bm25 + w_prior * metadata prior.
    # Chosen by a weight sweep on the reranker gold set; the same choice made with leave-one-idea-out
    # cross-validation scores nDCG@5 0.96 on held-out ideas (evals/results/reranker.json). The a-priori
    # weights 0.60/0.25/0.15 scored 0.92.
    w_semantic: float = 0.80
    w_lexical: float = 0.10
    w_prior: float = 0.10
    # Cosine similarity is rescaled from [sim_floor, sim_ceil] to [0, 1] before blending.
    sim_floor: float = 0.40
    sim_ceil: float = 0.85

    # Novelty bands on the closeness score s = mean(max similarity, top-k mean similarity).
    # Low novelty when s >= novelty_low_at, High novelty when s < novelty_high_below.
    # Defaults come from the gold set (see evals/results/novelty_calibration.json).
    novelty_top_k: int = 3
    # Own related work scored 0.775-0.913, other ideas' work 0.646-0.746 (evals/results/novelty.json).
    novelty_low_at: float = 0.77
    novelty_high_below: float = 0.75

    # Similar projects: pairs at or above this cosine similarity are flagged for faculty. Just above the
    # most similar different-project pair in the gold set (0.772); catches 4 of 5 re-worded duplicates.
    similar_threshold: float = 0.78

    # Submission chunking for evidence retrieval (~400 tokens, approximated as words * 1.3).
    chunk_words: int = 300
    chunk_overlap_words: int = 50
    evidence_w_semantic: float = 0.70  # rest is BM25

    # Checklist pre-classifier thresholds on signal = 0.5 * scaled similarity + 0.5 * keyword coverage.
    # Fitted on the 36 synthetic gold labels (evals/results/prior.json).
    prior_met_at: float = 0.40
    prior_missing_below: float = 0.30


@lru_cache
def get_ml_settings() -> MLSettings:
    return MLSettings()
