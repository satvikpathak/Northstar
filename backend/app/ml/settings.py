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
    # Fixed a priori (not tuned on the eval set); evals/run_evals.py reports a sensitivity sweep.
    w_semantic: float = 0.60
    w_lexical: float = 0.25
    w_prior: float = 0.15
    # Cosine similarity is rescaled from [sim_floor, sim_ceil] to [0, 1] before blending.
    sim_floor: float = 0.40
    sim_ceil: float = 0.85

    # Novelty bands on the closeness score s = mean(max similarity, top-k mean similarity).
    # Low novelty when s >= novelty_low_at, High novelty when s < novelty_high_below.
    # Defaults come from the gold set (see evals/results/novelty_calibration.json).
    novelty_top_k: int = 3
    novelty_low_at: float = 0.80
    novelty_high_below: float = 0.70

    # Similar projects: pairs at or above this cosine similarity are flagged for faculty.
    similar_threshold: float = 0.85

    # Submission chunking for evidence retrieval (~400 tokens, approximated as words * 1.3).
    chunk_words: int = 300
    chunk_overlap_words: int = 50
    evidence_w_semantic: float = 0.70  # rest is BM25

    # Checklist pre-classifier thresholds on signal = 0.5 * scaled similarity + 0.5 * keyword coverage.
    prior_met_at: float = 0.60
    prior_missing_below: float = 0.40


@lru_cache
def get_ml_settings() -> MLSettings:
    return MLSettings()
