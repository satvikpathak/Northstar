import pytest

from app.agents.tools.registry import ToolError, get_tool
from app.models import Review, Submission

from .conftest import ctx_for

TEXT = (
    "[page 1]\nIntroduction\nWe classify the sentiment of Amazon product reviews.\n"
    "[page 2]\nDataset\nWe use the IMDB dataset of 50,000 movie reviews from Hugging Face.\n"
    "[page 3]\nPlan\nWeek 1 data cleaning, week 2 baseline, week 3 transformer fine-tuning.\n"
)


@pytest.fixture
def long_submission(session, project):
    s = Submission(project_id=project.id, kind="text", stage="proposal", title="Report", text=TEXT)
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


async def test_find_evidence_returns_marked_passages(session, project, long_submission):
    ctx = ctx_for(session, project, "reviewer", submission_id=long_submission.id)
    out = await get_tool("find_evidence").handler(ctx, {"query": "IMDB dataset Hugging Face", "top_k": 2})
    assert out.output["results"][0]["marker"].startswith("[page")
    assert "IMDB" in " ".join(r["text"] for r in out.output["results"])
    assert ctx.state["evidence_index"][0] == long_submission.id


async def test_find_evidence_rejects_submissions_without_text(session, project):
    sub = Submission(project_id=project.id, kind="github", url="https://github.com/a/b")
    session.add(sub)
    session.commit()
    ctx = ctx_for(session, project, "reviewer", submission_id=sub.id)
    with pytest.raises(ToolError, match="no text"):
        await get_tool("find_evidence").handler(ctx, {"query": "tests"})
    with pytest.raises(ToolError, match="empty"):
        await get_tool("find_evidence").handler(ctx, {"query": "  "})


async def test_checklist_and_assessments_carry_the_ml_prior(session, project, checklist, long_submission):
    review = Review(project_id=project.id, submission_id=long_submission.id, checklist_id=checklist.id)
    session.add(review)
    session.commit()
    ctx = ctx_for(
        session,
        project,
        "reviewer",
        review_id=review.id,
        submission_id=long_submission.id,
        checklist_id=checklist.id,
    )
    out = await get_tool("get_checklist").handler(ctx, {})
    priors = {i["id"]: i.get("ml_prior") for i in out.output["items"]}
    assert all(p and p["label"] in ("likely_met", "unclear", "likely_missing") for p in priors.values())
    await get_tool("assess_item").handler(
        ctx,
        {
            "item_id": "data",
            "status": "met",
            "score": 1,
            "evidence": "We use the IMDB dataset",
            "feedback": "Good.",
        },
    )
    session.refresh(review)
    assert review.items[0]["prior"]["label"] == priors["data"]["label"]


@pytest.mark.parametrize(
    ("variant", "weights"),
    [
        ("coverage", {"similarity": 0.0, "coverage": 1.0}),
        ("similarity", {"similarity": 1.0, "coverage": 0.0}),
        ("combined", {"similarity": 0.5, "coverage": 0.5}),
    ],
)
async def test_the_stored_prior_states_its_configured_formula(
    session, project, checklist, long_submission, monkeypatch, variant, weights
):
    """The UI renders the formula from the payload, so it must carry the configured variant and weights."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "ml_prior_signal", variant)
    review = Review(project_id=project.id, submission_id=long_submission.id, checklist_id=checklist.id)
    session.add(review)
    session.commit()
    ctx = ctx_for(
        session,
        project,
        "reviewer",
        review_id=review.id,
        submission_id=long_submission.id,
        checklist_id=checklist.id,
    )
    await get_tool("assess_item").handler(
        ctx,
        {"item_id": "data", "status": "met", "score": 1, "evidence": "IMDB", "feedback": "Good."},
    )
    session.refresh(review)
    prior = review.items[0]["prior"]
    assert prior["variant"] == variant and prior["weights"] == weights
    settings = get_settings()
    assert prior["met_at"] == settings.ml_prior_met_at
    assert prior["missing_below"] == settings.ml_prior_missing_below
    expected = weights["similarity"] * prior["similarity"] + weights["coverage"] * prior["coverage"]
    assert abs(prior["signal"] - expected) < 1e-3


async def test_checklist_outside_a_review_has_no_prior(session, project, checklist):
    out = await get_tool("get_checklist").handler(ctx_for(session, project, "planner"), {})
    assert all("ml_prior" not in i for i in out.output["items"])


async def test_the_prior_can_be_hidden_from_the_reviewer(
    session, project, checklist, long_submission, monkeypatch
):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "ml_prior_in_checklist", False, raising=False)
    ctx = ctx_for(session, project, "reviewer", submission_id=long_submission.id, checklist_id=checklist.id)
    out = await get_tool("get_checklist").handler(ctx, {})
    assert all("ml_prior" not in i for i in out.output["items"])


async def test_hidden_prior_is_not_in_the_assess_item_reply(
    session, project, checklist, long_submission, monkeypatch
):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "ml_prior_in_checklist", False, raising=False)
    review = Review(project_id=project.id, submission_id=long_submission.id, checklist_id=checklist.id)
    session.add(review)
    session.commit()
    ctx = ctx_for(
        session,
        project,
        "reviewer",
        review_id=review.id,
        submission_id=long_submission.id,
        checklist_id=checklist.id,
    )
    args = {
        "item_id": "data",
        "status": "met",
        "score": 1,
        "evidence": "We use the IMDB dataset",
        "feedback": "Ok.",
    }
    out = await get_tool("assess_item").handler(ctx, args)
    assert "prior" not in out.output["recorded"]
    session.refresh(review)
    assert "prior" in review.items[0]  # still stored for the report and the evals
