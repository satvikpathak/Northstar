import pytest

from app.agents.tools.registry import ToolError, get_tool
from app.agents.tools.review import weighted_score
from app.models import Review, Submission

from .conftest import CHECKLIST_ITEMS, ctx_for


@pytest.fixture
def review(session, project, submission, checklist):
    r = Review(project_id=project.id, submission_id=submission.id, checklist_id=checklist.id)
    session.add(r)
    session.commit()
    session.refresh(r)
    return r


def rctx(session, project, review, submission):
    return ctx_for(
        session,
        project,
        "reviewer",
        review_id=review.id,
        submission_id=submission.id,
        checklist_id=review.checklist_id,
    )


def test_weighted_score_uses_weights_and_skips_na():
    assessed = [
        {"item_id": "problem", "status": "met", "score": 1.0},  # weight 2
        {"item_id": "data", "status": "partial", "score": 0.5},  # weight 1
        {"item_id": "tests", "status": "na", "score": 0.0},  # excluded
        {"item_id": "ghost", "status": "met", "score": 1.0},  # unknown id ignored
    ]
    assert weighted_score(assessed, CHECKLIST_ITEMS) == pytest.approx(83.3)
    assert weighted_score([], CHECKLIST_ITEMS) == 0.0
    # an item from another stage marked missing must not drag the score down
    stray = [{"item_id": "problem", "status": "met", "score": 1.0}, {"item_id": "tests", "status": "missing"}]
    assert weighted_score(stray, CHECKLIST_ITEMS, {"problem", "data"}) == 100.0


async def test_read_submission_chunks_text(session, project, submission):
    submission.text = "abcdefghij" * 100  # 1000 chars
    session.add(submission)
    session.commit()
    tool = get_tool("read_submission")
    out = await tool.handler(
        ctx_for(session, project, submission_id=submission.id), {"offset": 0, "limit": 600}
    )
    assert out.output["total_chars"] == 1000 and out.output["next_offset"] == 600
    assert len(out.output["text"]) == 600
    rest = await tool.handler(ctx_for(session, project, submission_id=submission.id), {"offset": 600})
    assert rest.output["next_offset"] is None and len(rest.output["text"]) == 400


async def test_read_submission_rejects_other_projects(session, project, submission, student):
    from app.models import Project

    other = Project(
        owner_id=student.id, title="x", idea="y", start_date=project.start_date, deadline=project.deadline
    )
    session.add(other)
    session.commit()
    with pytest.raises(ToolError, match="No such submission"):
        await get_tool("read_submission").handler(ctx_for(session, other), {"submission_id": submission.id})


async def test_read_submission_github_uses_repo_inspection(session, project, monkeypatch):
    from app.agents.tools import review as review_mod

    async def fake_inspect(url, start):
        return {"repo": {"full_name": "ana/sentiment"}, "key_files": {}}

    monkeypatch.setattr(review_mod, "inspect_repo", fake_inspect)
    sub = Submission(project_id=project.id, kind="github", url="https://github.com/ana/sentiment")
    session.add(sub)
    session.commit()
    out = await get_tool("read_submission").handler(ctx_for(session, project, submission_id=sub.id), {})
    assert out.output["repository"]["repo"]["full_name"] == "ana/sentiment"


async def test_assess_and_finalize_review(session, project, submission, review):
    assess = get_tool("assess_item")
    ctx = rctx(session, project, review, submission)
    quote = "We will use the IMDB dataset"
    out = await assess.handler(
        ctx, {"item_id": "data", "status": "met", "score": 0.9, "evidence": f'"{quote}"', "feedback": "Good."}
    )
    assert out.output["recorded"]["evidence_verified"] is True
    assert out.output["remaining_items"] == ["problem", "tests"]

    finalize = get_tool("finalize_review")
    args = {
        "summary": "Solid proposal.",
        "verdict": "Needs work",
        "strengths": ["Clear data source"],
        "next_actions": ["Sharpen the problem statement"],
        "schedule_status": "on_track",
    }
    with pytest.raises(ToolError, match="problem"):
        await finalize.handler(ctx, args)  # 'problem' applies to the proposal stage and is not assessed yet

    out = await assess.handler(
        ctx,
        {
            "item_id": "problem",
            "status": "partial",
            "score": 0.5,
            "evidence": "made-up quote",
            "feedback": "x",
        },
    )
    assert out.output["recorded"]["evidence_verified"] is False
    assert "not found verbatim" in out.output["note"]
    # re-assessing replaces the previous record
    await assess.handler(
        ctx,
        {
            "item_id": "problem",
            "status": "partial",
            "score": 0.6,
            "evidence": "reviews are noisy",
            "feedback": "x",
        },
    )
    done = await finalize.handler(ctx, args)
    session.refresh(review)
    assert review.status == "done"
    assert len(review.items) == 2
    # (2*0.6 + 1*0.9) / 3 = 0.7 -> 70.0; computed in code, not by the model
    assert review.overall_score == pytest.approx(70.0) and done.output["overall_score"] == pytest.approx(70.0)
    assert review.schedule_status == "on_track"
    assert ctx.state["review_finalized"] is True


async def test_assess_item_validation(session, project, submission, review):
    assess = get_tool("assess_item")
    ctx = rctx(session, project, review, submission)
    base = {"item_id": "data", "status": "met", "score": 0.9, "evidence": "x", "feedback": "y"}
    with pytest.raises(ToolError, match="Unknown checklist item"):
        await assess.handler(ctx, {**base, "item_id": "nope"})
    with pytest.raises(ToolError, match="between 0 and 1"):
        await assess.handler(ctx, {**base, "score": 7})
    with pytest.raises(ToolError, match="evidence is required"):
        await assess.handler(ctx, {**base, "evidence": "  "})
    out = await assess.handler(ctx, {**base, "status": "missing", "evidence": ""})
    assert out.output["recorded"]["score"] == 0.0  # missing is always 0
    with pytest.raises(ToolError, match="no review in progress"):
        await assess.handler(ctx_for(session, project, "reviewer"), base)


async def test_non_applicable_items_become_na_and_finalized_reviews_are_frozen(
    session, project, submission, review
):
    assess = get_tool("assess_item")
    ctx = rctx(session, project, review, submission)
    out = await assess.handler(
        ctx, {"item_id": "tests", "status": "missing", "score": 0, "evidence": "", "feedback": "No tests."}
    )
    assert out.output["recorded"]["status"] == "na" and "does not apply" in out.output["note"]
    for item_id in ("problem", "data"):
        await assess.handler(
            ctx,
            {
                "item_id": item_id,
                "status": "met",
                "score": 1,
                "evidence": "reviews are noisy",
                "feedback": "ok",
            },
        )
    args = {
        "summary": "s",
        "verdict": "Ready",
        "strengths": [],
        "next_actions": [],
        "schedule_status": "unknown",
    }
    done = await get_tool("finalize_review").handler(ctx, args)
    assert done.output["overall_score"] == 100.0
    with pytest.raises(ToolError, match="already done"):
        await assess.handler(
            ctx, {"item_id": "data", "status": "missing", "score": 0, "evidence": "", "feedback": "x"}
        )
