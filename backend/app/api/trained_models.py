"""Endpoints for the models ProjectPilot trained itself: text -> research areas / dataset task types."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import Field

from app.api.deps import CurrentUser
from app.schemas import StrictModel
from app.trained_models.service import get_trained_models

router = APIRouter(prefix="/api/ml", tags=["trained-models"])

READABLE = {"research_area": "research-area", "task_types": "task-type"}
MAX_CHARS = 8000  # far more than the 512 tokens the encoder reads


class ClassifyIn(StrictModel):
    text: str = Field(min_length=3, max_length=50_000)  # cut to MAX_CHARS before encoding
    top_k: int = Field(default=5, ge=1, le=20)


def _classify(name: str, body: ClassifyIn) -> dict:
    models = get_trained_models()
    if not models.available(name):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"The {READABLE[name]} model is not available on this server.",
        )
    try:
        return models.classify(name, body.text.strip()[:MAX_CHARS], body.top_k)
    except Exception as exc:  # noqa: BLE001 - e.g. the embedding model failed to load
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"Model error: {type(exc).__name__}"
        ) from exc


@router.post("/research-area")
def research_area(body: ClassifyIn, user: CurrentUser) -> dict:
    """Top-k arXiv categories (Model A) with calibrated probabilities."""
    return _classify("research_area", body)


@router.post("/task-types")
def task_types(body: ClassifyIn, user: CurrentUser) -> dict:
    """Top-k Hugging Face task categories (Model B) with calibrated probabilities."""
    return _classify("task_types", body)


@router.get("/trained-models")
def trained_models(user: CurrentUser) -> dict:
    """Which trained models are loaded, plus their training curves and test metrics for the UI."""
    models = get_trained_models()
    return {
        "models": [
            {"name": name, **info, "summary": models.summary(name)} for name, info in models.status().items()
        ]
    }
