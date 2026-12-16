"""The ML layer's view of its parameters.

The parameters themselves live in ``app/config.py`` (fields named ``ml_*``, env vars ``ML_*``) so there is one
place to read and change them. This module only lets the ML code write ``settings.chunk_words`` instead of
``get_settings().ml_chunk_words``. Nothing is copied: every attribute is looked up on the current app settings
when it is used.
"""

from __future__ import annotations

from typing import Any

from app.config import Settings, get_settings

PREFIX = "ml_"


class MLSettings:
    """Attribute access to ``Settings.ml_<name>``; keyword overrides are for evaluations and tests."""

    def __init__(self, base: Settings | None = None, **overrides: Any):
        self._base = base
        self._overrides = overrides

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        if name in self._overrides:
            return self._overrides[name]
        return getattr(self._base or get_settings(), PREFIX + name)


def get_ml_settings() -> MLSettings:
    """The ML parameters as the running app has them now (no caching here)."""
    return MLSettings()


def ml_parameters() -> list[dict[str, Any]]:
    """Every ML parameter with its env var, current value and the one-line description from config.py."""
    current = get_settings()
    return [
        {
            "name": name.removeprefix(PREFIX),
            "env": name.upper(),
            "value": getattr(current, name),
            "default": field.default,
            "description": field.description or "",
        }
        for name, field in Settings.model_fields.items()
        if name.startswith(PREFIX)
    ]
