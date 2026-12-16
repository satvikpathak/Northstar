import pytest
import respx
from sqlmodel import select

from app.agents.tools.registry import ToolError, get_tool
from app.ml.models import MLScore
from app.models import DatasetCandidate, Paper

from .conftest import ctx_for, pin

DATASET = {
    "source": "huggingface",
    "name": "IMDB",
    "url": "https://huggingface.co/datasets/stanfordnlp/imdb",
    "license": "other",
    "size": "50K reviews",
    "modality": "text",
    "description": "Movie reviews labelled positive/negative.",
    "fit_score": 80,
    "rationale": "Binary sentiment labels match objective 1.",
}


@respx.mock
async def test_save_dataset_candidate_verifies_and_dedupes(session, project):
    head = respx.head(pin(DATASET["url"])).respond(200)
    tool = get_tool("save_dataset_candidate")
    first = await tool.handler(ctx_for(session, project), dict(DATASET))
    assert first.output["action"] == "saved" and head.call_count == 1
    second = await tool.handler(
        ctx_for(session, project), {**DATASET, "fit_score": 65, "name": "IMDB reviews"}
    )
    assert second.output["action"] == "updated" and second.output["id"] == first.output["id"]
    rows = session.exec(select(DatasetCandidate).where(DatasetCandidate.project_id == project.id)).all()
    assert len(rows) == 1
    assert rows[0].link_ok is True and rows[0].verified_at is not None
    # The stored fit_score is the hybrid ML score; the agent's own score is kept in the breakdown.
    assert second.output["your_fit_score"] == 65 and second.output["fit_score"] == rows[0].fit_score
    score = session.exec(select(MLScore).where(MLScore.owner_id == rows[0].id)).one()
    assert score.inputs["llm_fit_score"] == 65 and rows[0].fit_score == round(100 * score.score)


@respx.mock
async def test_save_dataset_candidate_refuses_unverified_links(session, project):
    respx.head(pin("https://example.org/made-up")).respond(404)
    respx.get(pin("https://example.org/made-up")).respond(404)
    tool = get_tool("save_dataset_candidate")
    with pytest.raises(ToolError, match="did not verify"):
        await tool.handler(ctx_for(session, project), {**DATASET, "url": "https://example.org/made-up"})
    with pytest.raises(ToolError, match="fit_score"):
        await tool.handler(ctx_for(session, project), {**DATASET, "fit_score": 120})
    with pytest.raises(ToolError, match="not an absolute"):
        await tool.handler(ctx_for(session, project), {**DATASET, "url": "imdb"})
    with pytest.raises(ToolError, match="did not verify"):
        await tool.handler(ctx_for(session, project), {**DATASET, "url": "http://169.254.169.254/latest"})
    assert session.exec(select(DatasetCandidate)).all() == []


async def test_save_paper_dedupes_by_url(session, project):
    tool = get_tool("save_paper")
    args = {
        "title": "SemEval-2015 Task 10",
        "url": "https://arxiv.org/abs/1912.02387v1",
        "year": 2019,
        "venue": "arXiv",
        "authors": "Sara Rosenthal, Saif M Mohammad",
        "summary": "Shared task on Twitter sentiment.",
        "relevance": "Evaluation protocol to reuse.",
    }
    first = await tool.handler(ctx_for(session, project), args)
    again = await tool.handler(ctx_for(session, project), {**args, "cited_by": 300})
    assert again.output["action"] == "updated" and again.output["id"] == first.output["id"]
    paper = session.exec(select(Paper)).one()
    assert paper.cited_by == 300 and paper.year == 2019
