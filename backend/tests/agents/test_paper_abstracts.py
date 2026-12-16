"""Novelty and ranking embed a paper's real abstract (from the search result), not the agent's summary."""

import respx
from sqlmodel import select

from app.agents.tools.registry import get_tool
from app.ml.service import paper_text
from app.models import Paper

from .conftest import ctx_for
from .payloads import ARXIV_FEED, OPENALEX_WORKS

SAVE = {
    "title": "Optimal architecture for sentiment",
    "venue": "Scientific Reports",
    "authors": "Wiam Saidi",
    "summary": "An LLM-written two-sentence summary.",
    "relevance": "Baseline.",
}


@respx.mock
async def test_saved_paper_keeps_the_searched_abstract(session, project):
    respx.get("https://api.openalex.org/works").respond(200, json=OPENALEX_WORKS)
    ctx = ctx_for(session, project, "datasets")
    await get_tool("search_papers").handler(ctx, {"query": "sentiment"})
    # the agent passes the DOI in another spelling: still the same work
    await get_tool("save_paper").handler(ctx, {**SAVE, "url": "http://dx.doi.org/10.1038/S41598-025-22064-5"})
    paper = session.exec(select(Paper)).one()
    assert paper.abstract == "Sentiment analysis is hard."
    assert paper_text(paper) == f"{paper.title}. Sentiment analysis is hard."


@respx.mock
async def test_arxiv_abstract_is_kept_too(session, project):
    respx.get("https://export.arxiv.org/api/query").respond(200, text=ARXIV_FEED)
    ctx = ctx_for(session, project, "datasets")
    found = (await get_tool("search_arxiv").handler(ctx, {"query": "sentiment"})).output["papers"][0]
    await get_tool("save_paper").handler(ctx, {**SAVE, "title": found["title"], "url": found["url"]})
    paper = session.exec(select(Paper)).one()
    assert paper.abstract == found["abstract"] and paper.abstract


async def test_a_paper_without_a_search_result_falls_back_to_the_summary(session, project):
    ctx = ctx_for(session, project, "datasets")
    await get_tool("save_paper").handler(ctx, {**SAVE, "url": "https://example.org/unknown"})
    paper = session.exec(select(Paper)).one()
    assert paper.abstract == "" and paper_text(paper).endswith("An LLM-written two-sentence summary.")
