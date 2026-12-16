"""The ML tools encode text (CPU work, seconds on a real model). They must not block the event loop that
serves every other request and agent run: a coroutine running alongside them has to keep making progress."""

import asyncio
import time

import pytest

from app.agents.tools.registry import get_tool
from app.ml.encoder import HashEncoder, set_encoder
from app.models import Review, Submission

from .conftest import ctx_for
from .test_evidence_tool import TEXT

DELAY = 0.25  # seconds every encode call takes


class SlowEncoder(HashEncoder):
    def encode(self, texts):
        time.sleep(DELAY)  # stands in for the ONNX model working on the CPU
        return super().encode(texts)


@pytest.fixture
def slow_encoder():
    set_encoder(SlowEncoder())
    yield
    set_encoder(None)


async def ticks_during(coro) -> tuple[object, int]:
    """Run ``coro`` while a second coroutine counts 10 ms ticks; return its result and the tick count."""
    ticks = 0
    done = asyncio.Event()

    async def ticker() -> None:
        nonlocal ticks
        while not done.is_set():
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(ticker())
    try:
        result = await coro
    finally:
        done.set()
        await task
    return result, ticks


@pytest.fixture
def submission(session, project):
    s = Submission(project_id=project.id, kind="text", stage="proposal", title="Report", text=TEXT)
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


async def test_find_evidence_keeps_the_event_loop_responsive(session, project, submission, slow_encoder):
    ctx = ctx_for(session, project, "reviewer", submission_id=submission.id)
    out, ticks = await ticks_during(get_tool("find_evidence").handler(ctx, {"query": "IMDB dataset"}))
    assert "IMDB" in " ".join(r["text"] for r in out.output["results"])
    assert ticks >= 10  # two encode calls of 0.25 s: a blocked loop would tick once or twice


async def test_checklist_priors_keep_the_event_loop_responsive(
    session, project, checklist, submission, slow_encoder
):
    review = Review(project_id=project.id, submission_id=submission.id, checklist_id=checklist.id)
    session.add(review)
    session.commit()
    ctx = ctx_for(
        session,
        project,
        "reviewer",
        review_id=review.id,
        submission_id=submission.id,
        checklist_id=checklist.id,
    )
    out, ticks = await ticks_during(get_tool("get_checklist").handler(ctx, {}))
    assert all(i.get("ml_prior") for i in out.output["items"])
    assert ticks >= 10


async def test_saving_a_paper_rescores_off_the_event_loop(session, project, slow_encoder):
    ctx = ctx_for(session, project, "datasets")
    args = {
        "title": "Sentiment analysis of product reviews",
        "url": "https://example.org/paper",
        "venue": "ACL",
        "authors": "A. Author",
        "summary": "Reviews are classified by sentiment.",
        "relevance": "Baseline.",
    }
    out, ticks = await ticks_during(get_tool("save_paper").handler(ctx, args))
    assert out.output["action"] == "saved"
    assert ticks >= 10
