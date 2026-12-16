"""Settings from environment variables (see .env.example)."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "ProjectPilot"
    environment: str = "development"  # development | production | test
    database_url: str = "sqlite:///./data/projectpilot.db"
    jwt_secret: str = "change-me-in-production"
    jwt_expiry_hours: int = 72
    cors_origins: str = "http://localhost:3000"
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 20
    faculty_invite_code: str = "faculty-demo"  # required to self-register as faculty

    anthropic_api_key: str | None = None
    default_model: str = "claude-opus-5-5"
    github_token: str | None = None  # optional, raises GitHub API rate limits
    hf_token: str | None = None  # optional, Hugging Face Hub search works without it

    # Cost and abuse guard (0 or less turns a cap off); exceeding one returns 429 before a run starts.
    max_daily_cost_usd_per_project: float = 5.0  # model spend per project per UTC day
    max_runs_per_hour_per_user: int = 30  # agent runs a user may start in any rolling hour
    # Model spend across ALL projects and users per UTC day: protects the one API key once the site is public.
    max_daily_cost_usd_global: float = 3.0
    # Output cap of every agent model call. The spend ledger reserves each call's worst case before sending it
    # (this many output tokens on the call and on a possible refusal fallback attempt:
    # 16,000 x ($20 + $25)/M = $0.72 on Opus 5.5, before input), so a larger value leaves less of the daily
    # caps usable.
    # The largest real agent turn measured so far used ~7,300 output tokens; a turn that hits the cap stops
    # with a clear error (stop_reason max_tokens) instead of running a half-written tool call.
    agent_max_tokens: int = 16000

    checkin_cron: str = "0 9 * * MON"  # weekly autonomous check-in
    scheduler_enabled: bool = True
    seed_demo: bool = True

    # ---- Local ML layer (backend/app/ml). Every retrieval and ranking parameter lives here, once. ----
    # Each field is read when the ML code runs (through app.ml.settings), never copied at import time.
    # Override any of them with the upper-case env var, e.g. ML_EVIDENCE_TOP_K=5, then restart the API.
    # The Evaluation page (/evals) shows the values the running server uses.

    # Embedding model
    ml_encoder: str = Field(
        "fastembed", description="fastembed = local ONNX model; hash = no-model test encoder"
    )
    ml_embed_model: str = Field(
        "BAAI/bge-small-en-v1.5", description="Embedding model (MIT licence, 384 dims)"
    )
    ml_embed_cache_dir: str | None = Field(
        None, description="Where the model files are (Docker: /opt/models)"
    )
    ml_allow_model_download: bool = Field(
        False,
        description="Download the model at run time if it is not cached (development only; the image has it)",
    )
    # One ONNX thread and small batches keep peak memory near 265 MiB (measured; 290+ MiB with batch 32) and
    # leave the CPU to the API on a 0.1-CPU host.
    ml_embed_threads: int | None = Field(1, description="ONNX Runtime CPU threads (empty = automatic)")
    ml_embed_batch_size: int = Field(4, description="Texts embedded per batch")
    ml_warmup: bool = Field(True, description="Load the embedding model in the background at start-up")
    ml_model_wait_seconds: float = Field(
        2.0, description="How long a request waits for a model still loading before it falls back"
    )
    ml_background_wait_seconds: float = Field(
        180.0, description="How long a background task waits for a model still loading"
    )
    ml_workers: int = Field(
        2,
        description="Concurrent embedding-model calls in the process, and the threads that run agent ML work "
        "off the event loop",
    )

    # Evidence retrieval for the reviewer (the RAG part): chunk the submission, embed, search.
    # 150 words: largest Recall@1 gain over chance among the sizes compared (evals/results/evidence.json).
    ml_chunk_words: int = Field(150, description="Chunk size in words (about 200 tokens)")
    ml_chunk_max_tokens: int = Field(
        512, description="Model tokens per chunk at most (bge-small's window; longer chunks are shrunk)"
    )
    ml_chunk_overlap_words: int = Field(30, description="Words shared by neighbouring chunks")
    ml_evidence_top_k: int = Field(
        3, description="Passages find_evidence returns when the agent gives no top_k"
    )
    ml_evidence_min_score: float = Field(0.0, description="Drop passages whose hybrid score is below this")
    ml_evidence_w_semantic: float = Field(
        0.70, description="Passage score = this x cosine + (1 - this) x BM25 (max-normalised)"
    )

    # Hybrid reranker for datasets and papers: fit = w_semantic*semantic + w_lexical*BM25 + w_prior*prior.
    # The defaults are the best point of the in-sample weight sweep on the gold set (so that score is
    # optimistic); the held-out estimate is the leave-one-idea-out selection, which picked the same weights in
    # 7 of 8 folds. Both numbers and the a-priori 0.60/0.25/0.15 are in evals/results/reranker.json.
    ml_w_semantic: float = Field(0.70, description="Reranker weight of embedding similarity")
    ml_w_lexical: float = Field(0.20, description="Reranker weight of BM25 keyword match")
    ml_w_prior: float = Field(
        0.10, description="Reranker weight of metadata (link, licence, popularity, year)"
    )
    ml_sim_floor: float = Field(0.40, description="Cosine at or below this counts as 0 similarity")
    ml_sim_ceil: float = Field(0.85, description="Cosine at or above this counts as full similarity")

    # Novelty: closeness = mean(best similarity, mean of the top-k similarities) to saved related work.
    # Calibrated within field (evals/results/novelty.json): low_at is the cut between same-task and
    # same-field different-task paper sets; high_below sits under the lowest same-task closeness, so Medium
    # is the range where the two overlap and the score cannot tell.
    ml_novelty_top_k: int = Field(3, description="Related works averaged for the novelty closeness")
    ml_novelty_low_at: float = Field(0.825, description="Closeness at or above this = very close work (Low)")
    ml_novelty_high_below: float = Field(0.74, description="Closeness below this = no close work (High)")

    # Similar projects: just above the closest different-project pair in the gold set (0.772).
    ml_similar_threshold: float = Field(
        0.78, description="Project pairs at or above this similarity are flagged"
    )
    ml_similar_max_projects: int = Field(
        2000, description="Newest projects compared for similarity (bounds the faculty pair matrix)"
    )

    # Checklist pre-classifier. signal = keyword coverage, scaled best-chunk similarity, or their mean
    # ("combined"); evals/run_evals.py compares the three with leave-one-report-out cross-validation, and a
    # nested selection picked coverage in 5 of 6 folds. The embedding model still finds the best-matching
    # passage the prior points the reviewer to.
    ml_prior_signal: str = Field(
        "coverage", description="Pre-classifier signal: coverage, similarity or combined (their mean)"
    )
    ml_prior_met_at: float = Field(0.30, description="Signal at or above this = likely met")
    ml_prior_missing_below: float = Field(0.16, description="Signal below this = likely missing")
    ml_prior_in_checklist: bool = Field(
        True, description="Show the prior to the reviewer agent (off: measure the LLM without the hint)"
    )

    @model_validator(mode="after")
    def _refuse_test_encoder_in_production(self) -> "Settings":
        # A boot guard: the API (which reads the settings at import) refuses to start. The hashing encoder is
        # a no-model lexical baseline for tests; in production every ML score must come from the real model.
        if self.is_production and self.ml_encoder.strip().lower() == "hash":
            raise ValueError(
                "Refusing to start: ML_ENCODER=hash (the no-model test encoder) is not allowed when "
                "ENVIRONMENT=production; use ML_ENCODER=fastembed"
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in ("production", "prod")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
