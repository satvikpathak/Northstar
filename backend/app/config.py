"""Settings from environment variables (see .env.example): the one place for the app's tunables.

Every field below can be overridden with its upper-case name as an environment variable (or in backend/.env),
for example ``AGENT_MAX_TOKENS=4000`` or ``ML_EVIDENCE_TOP_K=5``; restart the API afterwards. Editing a
default here with ``uvicorn --reload`` running reloads by itself.

Tuning map: the knobs that are NOT in this file
- Each agent's prompt, model, effort, tools and max steps: ``app/agents/seeds/agents.yaml``. It is copied
  into the database (missing agents on every start), so on a running app change them on Admin > Agents (or
  edit the YAML, then "Reset to default").
- Models the Admin page may choose, and their prices: ``app/agents/pricing.py`` (``PRICES``).
- The trained models' weights, labels, default threshold and temperature:
  ``training/artifacts/<model>/head.json`` (override the thresholds here: ``trained_models_threshold_*``).
- The weekly check-in prompt: ``app/services/checkin.py`` (``NUDGE_SYSTEM_PROMPT``).
- Frontend limits that must match these values: ``frontend/src/lib/limits.ts``.

Called by: nearly every module, through get_settings() (app.ml code through app.ml.settings).
Calls: nothing in the app: reads environment variables and backend/.env.
"""

import os
from collections.abc import Mapping
from datetime import datetime
from functools import lru_cache
from urllib.parse import parse_qs, urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ---- App, auth and uploads ----
    app_name: str = "ProjectPilot"
    environment: str = "development"  # development | production | test
    database_url: str = "sqlite:///./data/projectpilot.db"
    jwt_secret: str = "change-me-in-production"
    jwt_expiry_hours: int = 72
    cors_origins: str = "http://localhost:3000"
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 20  # largest PDF upload (413 above); frontend MAX_UPLOAD_MB must match
    max_text_chars: int = 200_000  # longest pasted text submission (422 above)
    pdf_max_pages: int = 300  # pages read from an uploaded PDF
    pdf_max_chars: int = 200_000  # characters kept from an uploaded PDF (roughly 50k tokens)
    faculty_invite_code: str = "faculty-demo"  # required to self-register as faculty

    # ---- Claude and external API keys ----
    # The owner's Claude key, read ONLY by offline owner tools (python -m app.cli demo-run). The web app never
    # uses it: agent runs use the signed-in user's own key (app.services.user_keys) or replay a recording.
    anthropic_api_key: str | None = None
    # Encrypts users' own API keys at rest (Fernet; any random string of 32+ characters). Unset: key storage
    # is off and every visitor gets demo mode. Changing it makes saved keys unreadable (users save them
    # again).
    key_encryption_secret: str | None = None
    # Default model of a new AgentConfig row (models.py) and of the check-in when the mentor row is missing;
    # the seeded agents set their own model in agents.yaml / the Admin page.
    default_model: str = "claude-opus-5-5"
    github_token: str | None = None  # optional, raises GitHub API rate limits
    hf_token: str | None = None  # optional, Hugging Face Hub search works without it

    # ---- Spend caps (Claude agents) ----
    # Cost and abuse guard (0 or less turns a cap off); exceeding one returns 429 before a run starts.
    max_daily_cost_usd_per_project: float = 5.0  # model spend per project per UTC day
    max_runs_per_hour_per_user: int = 30  # agent runs a user may start in any rolling hour
    # Model spend across ALL projects and users per UTC day: protects the one API key once the site is public.
    max_daily_cost_usd_global: float = 3.0
    # Limit boost window (e.g. a live demo day): from LIMIT_BOOST_START up to LIMIT_BOOST_END (ISO times
    # with a zone) each BOOST_* value that is set replaces its normal limit; outside the window, or when a
    # BOOST_* value is unset, the normal limit applies. Read via app.services.limit_boost.effective_limit.
    limit_boost_start: datetime | None = None
    limit_boost_end: datetime | None = None
    boost_max_daily_cost_usd_global: float | None = None
    boost_max_daily_cost_usd_per_project: float | None = None
    boost_max_runs_per_hour_per_user: int | None = None
    boost_agent_run_rate_limit_ip: int | None = None

    @field_validator(
        "limit_boost_start",
        "limit_boost_end",
        "boost_max_daily_cost_usd_global",
        "boost_max_daily_cost_usd_per_project",
        "boost_max_runs_per_hour_per_user",
        "boost_agent_run_rate_limit_ip",
        mode="before",
    )
    @classmethod
    def _blank_boost_is_unset(cls, value: object) -> object:
        """An empty env var (a key left blank on the host) means "not set", not a parse error at startup."""
        return None if isinstance(value, str) and not value.strip() else value

    # Output cap of every agent model call. The spend ledger reserves each call's worst case before sending it
    # (this many output tokens on the call and on a possible refusal fallback attempt:
    # 16,000 x ($20 + $25)/M = $0.72 on Opus 5.5, before input), so a larger value leaves less of the daily
    # caps usable.
    # The largest real agent turn measured so far used ~7,300 output tokens; a turn that hits the cap stops
    # with a clear error (stop_reason max_tokens) instead of running a half-written tool call.
    agent_max_tokens: int = 16000

    # ---- Agent loop (app/agents/runtime.py, app/api/agents_routes.py) ----
    agent_history_turns: int = 12  # earlier chat messages sent back to the model with each new message
    agent_max_delegation_depth: int = 2  # mentor (0) -> specialist (1) -> specialist (2), never deeper
    agent_tool_result_chars: int = 30000  # characters of one tool result the model sees (the rest is cut)
    agent_trace_output_chars: int = 20000  # characters of one tool result kept in the trace and SSE stream
    agent_thinking_display: str = "summarized"  # how adaptive thinking comes back: summarized | omitted
    chat_max_chars: int = 8000  # longest chat message or agent task a user may send (422 above)
    sse_ping_seconds: int = 15  # keep-alive ping on agent streams, so proxies do not close an idle stream
    nudge_max_tokens: int = 4000  # output cap of the weekly check-in message
    planner_buffer_pct: float = 15.0  # contingency added to every task when the planner gives none

    # ---- Production edge ----
    # Production edge (docs/DEPLOYMENT.md). EDGE_SECRET: the Cloudflare Worker sends it on every request; with
    # it set, requests without it are refused (only GET /api/health is exempt). CRON_SECRET: bearer for
    # /api/cron/*.
    edge_secret: str = ""
    cron_secret: str = ""
    log_json: bool | None = None  # JSON log lines (Cloud Logging); default on in production
    keep_upload_files: bool = True  # False on Render: its disk is lost on restart; the text is in the DB
    # Startup closes 'running' runs only if older than this (0 = all); production: above the request timeout
    interrupted_run_grace_s: int = 0

    # ---- Database and rate limits ----
    # Database pool. Small on purpose: max instances x (size + overflow) must stay far under the pooler limit,
    # and connections are recycled before Neon drops idle ones (its compute suspends after 5 idle minutes).
    db_pool_size: int = 5  # 0 = no pool: every connection closes when its request ends
    db_max_overflow: int = 5
    db_pool_recycle_s: int = 240

    # Shared (database-backed) rate limits with fixed windows. 0 or less turns a limit off.
    auth_rate_window_s: int = 600
    auth_rate_limit_ip: int = 30  # login attempts per client IP per window
    auth_rate_limit_email: int = 10  # login attempts per account email AND client address per window
    # per account email over all addresses: stops guessing spread over many addresses, but one address alone
    # cannot lock the owner out
    auth_rate_limit_email_global: int = 50
    register_rate_limit_ip: int = 5  # accounts created per client IP per hour
    register_rate_limit_ip_day: int = 20  # ... and per UTC day
    agent_run_rate_limit_ip: int = 20  # agent runs started per client IP per hour, across all accounts
    # Local-model endpoints (trained classifiers, novelty insights, similar projects): CPU work per request.
    local_model_rate_limit_user: int = 120  # requests per user per window, all of them together
    local_model_rate_window_s: int = 600

    # ---- Weekly check-in (app/services/checkin.py: assess_health). Health: behind / at risk / on track ----
    checkin_cron: str = "0 9 * * MON"  # weekly autonomous check-in
    scheduler_enabled: bool = True
    seed_demo: bool = True
    # The public read-only demo (app/services/public_demo.py): safe in production. Off unless PUBLIC_DEMO=1.
    public_demo: bool = False
    demo_session_rate_limit_ip: int = 30  # one-click demo sessions per client IP per hour
    demo_replay_rate_limit_ip: int = 60  # recorded-run replays per client IP per hour in demo sessions
    replay_streams_ip: int = 3  # replay streams open at once per client IP (app/demo/replay_slots.py)
    replay_streams_total: int = 40  # ... and in all
    checkin_gap_behind_pct: int = 30  # behind: work done trails time elapsed by this many percentage points
    checkin_gap_at_risk_pct: int = 15  # at risk: ... by this many points
    checkin_overdue_behind_count: int = 2  # behind: this many milestones overdue
    checkin_critical_overdue_days: int = 7  # behind: a critical-path milestone overdue longer than this
    checkin_score_behind: int = 40  # behind: the latest review scored below this
    checkin_score_at_risk: int = 60  # at risk: the latest review scored below this
    checkin_due_soon_days: int = 7  # at risk: a milestone due within this many days has not started
    checkin_no_commit_age_days: int = 7  # at risk: no commits in the window once the project is this old
    checkin_no_plan_elapsed_pct: int = 25  # at risk: no milestone plan once this share of the time has gone
    checkin_final_days: int = 14  # at risk: this many days or fewer to the deadline ...
    checkin_final_done_pct: int = 75  # ... with less than this share of the planned work done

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
    ml_evidence_max_top_k: int = Field(
        8, description="Most passages find_evidence returns, whatever top_k the agent asks for"
    )
    ml_evidence_max_chunk_chars: int = Field(
        2400, description="Characters of one passage shown to the agent (the rest is cut)"
    )
    # BM25 settings are not part of the score fingerprint either (see the note above ml_downloads_scale).
    ml_bm25_k1: float = Field(
        1.5, description="BM25 term-frequency saturation (higher: repeated words count longer)"
    )
    ml_bm25_b: float = Field(0.75, description="BM25 document-length normalisation (0 = none, 1 = full)")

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
    # Not part of the score fingerprint (app/ml/service.py), unlike the weights above: after changing the BM25
    # or prior settings, saved fit scores update only when a project's texts or weights change.
    ml_downloads_scale: int = Field(
        1_000_000, description="Dataset downloads that earn full popularity in the prior (log scale)"
    )
    ml_citations_scale: int = Field(
        10_000, description="Paper citations that earn full popularity in the prior (log scale)"
    )
    ml_recency_years: int = Field(15, description="Age in years at which a paper gets no recency credit")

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

    # ---- Our trained models (app/trained_models). Weights, labels, default threshold and temperature are in
    # training/artifacts/<model>/head.json. ----
    # Folder with research_area/ and task_types/ (empty: /opt/trained, then training/artifacts in a checkout)
    trained_models_dir: str | None = None
    trained_models_embed_cache_dir: str | None = None  # fastembed cache, used only without the shared encoder
    trained_models_top_k: int = 5  # labels returned per model when the caller gives no top_k
    trained_models_max_chars: int = 8000  # text cut before encoding (the encoder reads 512 tokens anyway)
    # Decision thresholds; empty = the value chosen on validation and saved in head.json (0.35, 0.325)
    trained_models_threshold_research_area: float | None = None
    trained_models_threshold_task_types: float | None = None

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in ("production", "prod")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


MIN_SECRET_LEN = 32
DEFAULT_JWT_SECRETS = {"change-me-in-production", "change-me", "changeme", "secret"}
SAFE_SSLMODES = {"require", "verify-ca", "verify-full"}


def production_problems(settings: Settings, env: Mapping[str, str] | None = None) -> list[str]:
    """Why this configuration must not serve production traffic (empty = fine). Never includes the values."""
    env = os.environ if env is None else env
    problems: list[str] = []
    if not settings.is_production:
        if env.get("RENDER"):  # Render sets RENDER=true: a deploy that forgot ENVIRONMENT=production
            problems.append("running on Render but ENVIRONMENT is not production")
        return problems
    if settings.jwt_secret in DEFAULT_JWT_SECRETS or len(settings.jwt_secret) < MIN_SECRET_LEN:
        problems.append(f"JWT_SECRET is a default or shorter than {MIN_SECRET_LEN} characters")
    if len(settings.edge_secret) < MIN_SECRET_LEN:
        problems.append(f"EDGE_SECRET is missing or shorter than {MIN_SECRET_LEN} characters")
    secret = settings.key_encryption_secret or ""
    if secret and len(secret) < MIN_SECRET_LEN:  # unset is fine: key storage is off, demo mode only
        problems.append(f"KEY_ENCRYPTION_SECRET is shorter than {MIN_SECRET_LEN} characters")
    if settings.seed_demo:
        problems.append("SEED_DEMO is on (the demo accounts have a public password); set SEED_DEMO=false")
    if settings.max_daily_cost_usd_global <= 0:
        problems.append("MAX_DAILY_COST_USD_GLOBAL is 0 or below (no cap on the total Claude spend)")
    if env.get("LLM_FAKE", "").strip().lower() in ("1", "true", "yes", "on"):
        problems.append("LLM_FAKE is on (scripted fake model)")
    if settings.ml_encoder.strip().lower() == "hash":  # every production ML score must come from the model
        problems.append("ML_ENCODER is hash (the no-model test encoder); use fastembed")
    url = settings.database_url
    if url.startswith("sqlite"):
        problems.append("DATABASE_URL is SQLite; production needs Postgres")
    elif url.startswith(("postgres://", "postgresql")):
        sslmode = parse_qs(urlparse(url).query).get("sslmode", [""])[0]
        if sslmode not in SAFE_SSLMODES:
            problems.append("DATABASE_URL must set sslmode=require (or verify-full)")
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
