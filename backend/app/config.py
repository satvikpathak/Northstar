"""Settings from environment variables (see .env.example)."""

import os
from collections.abc import Mapping
from functools import lru_cache
from urllib.parse import parse_qs, urlparse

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

    # Production edge (docs/DEPLOYMENT.md). EDGE_SECRET: the Cloudflare Worker sends it on every request; with
    # it set, requests without it are refused (only GET /api/health is exempt). CRON_SECRET: bearer for
    # /api/cron/*.
    edge_secret: str = ""
    cron_secret: str = ""
    log_json: bool | None = None  # JSON log lines (Cloud Logging); default on in production
    keep_upload_files: bool = True  # False on Render: its disk is lost on restart; the text is in the DB
    # Startup closes 'running' runs only if older than this (0 = all); production: above the request timeout
    interrupted_run_grace_s: int = 0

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

    checkin_cron: str = "0 9 * * MON"  # weekly autonomous check-in
    scheduler_enabled: bool = True
    seed_demo: bool = True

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
    if settings.seed_demo:
        problems.append("SEED_DEMO is on (the demo accounts have a public password); set SEED_DEMO=false")
    if env.get("LLM_FAKE", "").strip().lower() in ("1", "true", "yes", "on"):
        problems.append("LLM_FAKE is on (scripted fake model)")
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
