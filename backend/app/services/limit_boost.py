"""Limits with an optional boost window: higher caps for a set period (a demo day), normal ones otherwise.

``effective_limit(name, now)`` returns the ``BOOST_<NAME>`` setting when ``now`` is inside
``[LIMIT_BOOST_START, LIMIT_BOOST_END)`` and that boost value is set, else the normal setting. Every
place that enforces a boostable limit reads it through here, so a boost never applies to one check and
not another. The hard ceiling on spend stays the provider's own monthly limit on the API key.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.config import get_settings

BOOSTABLE = (
    "max_daily_cost_usd_global",
    "max_daily_cost_usd_per_project",
    "max_runs_per_hour_per_user",
    "agent_run_rate_limit_ip",
)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def boost_active(now: datetime | None = None) -> bool:
    settings = get_settings()
    start, end = settings.limit_boost_start, settings.limit_boost_end
    if start is None or end is None:
        return False
    now = _aware(now or datetime.now(UTC))
    return _aware(start) <= now < _aware(end)


def effective_limit(name: str, now: datetime | None = None) -> float:
    """The limit ``name`` in force at ``now`` (default: the current time)."""
    if name not in BOOSTABLE:
        raise KeyError(f"{name} is not a boostable limit")
    settings = get_settings()
    if boost_active(now):
        boosted = getattr(settings, f"boost_{name}")
        if boosted is not None:
            return boosted
    return getattr(settings, name)
