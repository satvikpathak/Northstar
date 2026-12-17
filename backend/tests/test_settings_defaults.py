"""Pin the defaults of every tunable moved into app/config.py.

These values were literals in the modules that use them (runtime.py, agents_routes.py, checkin.py,
evidence.py, rerank.py, pdf.py, submissions.py, planning.py, trained_models) before they moved to one place.
Changing one is allowed, but it is a behaviour change and must be done on purpose: update this test in the
same commit.
"""

from __future__ import annotations

import pytest

from app.config import Settings

MOVED_DEFAULTS = {
    # Claude agents
    "agent_history_turns": 12,
    "agent_max_delegation_depth": 2,
    "agent_tool_result_chars": 30000,
    "agent_trace_output_chars": 20000,
    "agent_thinking_display": "summarized",
    "chat_max_chars": 8000,
    "sse_ping_seconds": 15,
    "nudge_max_tokens": 4000,
    "planner_buffer_pct": 15.0,
    # Uploads
    "max_text_chars": 200_000,
    "pdf_max_pages": 300,
    "pdf_max_chars": 200_000,
    # Local ML layer
    "ml_evidence_max_top_k": 8,
    "ml_evidence_max_chunk_chars": 2400,
    "ml_bm25_k1": 1.5,
    "ml_bm25_b": 0.75,
    "ml_downloads_scale": 1_000_000,
    "ml_citations_scale": 10_000,
    "ml_recency_years": 15,
    # Weekly check-in health rules
    "checkin_gap_behind_pct": 30,
    "checkin_gap_at_risk_pct": 15,
    "checkin_overdue_behind_count": 2,
    "checkin_critical_overdue_days": 7,
    "checkin_score_behind": 40,
    "checkin_score_at_risk": 60,
    "checkin_due_soon_days": 7,
    "checkin_no_commit_age_days": 7,
    "checkin_no_plan_elapsed_pct": 25,
    "checkin_final_days": 14,
    "checkin_final_done_pct": 75,
    # Trained models (None = use the value in head.json / the built-in search order)
    "trained_models_dir": None,
    "trained_models_embed_cache_dir": None,
    "trained_models_top_k": 5,
    "trained_models_max_chars": 8000,
    "trained_models_threshold_research_area": None,
    "trained_models_threshold_task_types": None,
}


@pytest.mark.parametrize(("name", "value"), sorted(MOVED_DEFAULTS.items()))
def test_moved_default_is_unchanged(name, value):
    assert Settings.model_fields[name].default == value


def test_bm25_class_defaults_match_settings():
    import inspect

    from app.ml.bm25 import BM25

    params = inspect.signature(BM25.__init__).parameters
    assert params["k1"].default == Settings.model_fields["ml_bm25_k1"].default
    assert params["b"].default == Settings.model_fields["ml_bm25_b"].default


def test_request_limits_follow_settings():
    from app.api.agents_routes import ChatIn, RunIn
    from app.api.trained_models import ClassifyIn

    def max_length(model, field):
        return next(m.max_length for m in model.model_fields[field].metadata if hasattr(m, "max_length"))

    assert max_length(ChatIn, "message") == 8000
    assert max_length(RunIn, "task") == 8000
    assert ClassifyIn.model_fields["top_k"].default == 5


def test_trained_threshold_override(tmp_path, monkeypatch):
    """A threshold setting replaces the head.json value; None keeps it (the default)."""
    from app.config import get_settings
    from app.trained_models.service import REPO_ARTIFACTS, TrainedModels

    if not (REPO_ARTIFACTS / "research_area" / "head.json").exists():
        pytest.skip("trained weights not in this checkout")
    kept = TrainedModels(REPO_ARTIFACTS, encoder=lambda texts: None)
    # Model A (wide & deep, feat/better-models) picked 0.35 on validation; the MLP-only model had 0.825
    assert kept.heads["research_area"].threshold == pytest.approx(0.35)
    settings = get_settings().model_copy(update={"trained_models_threshold_research_area": 0.5})
    changed = TrainedModels(REPO_ARTIFACTS, encoder=lambda texts: None, settings=settings)
    assert changed.heads["research_area"].threshold == 0.5
    assert changed.heads["task_types"].threshold == kept.heads["task_types"].threshold
