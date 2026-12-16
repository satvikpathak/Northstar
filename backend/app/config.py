"""Settings from environment variables (see .env.example)."""

from functools import lru_cache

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
    # (this many output tokens at the model's price: 16,000 x $20/M = $0.32 on Opus 5.5), so a larger value
    # leaves less of the daily caps usable (64,000 reserved $1.28 a call and stopped a $3.00 day at ~$1.50).
    # The largest real agent turn measured so far used ~7,300 output tokens; a turn that hits the cap stops
    # with a clear error (stop_reason max_tokens) instead of running a half-written tool call.
    agent_max_tokens: int = 16000

    checkin_cron: str = "0 9 * * MON"  # weekly autonomous check-in
    scheduler_enabled: bool = True
    seed_demo: bool = True

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in ("production", "prod")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
