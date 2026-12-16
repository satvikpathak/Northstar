import httpx
import pytest
import respx

from app.agents.tools import papers
from app.agents.tools.registry import ToolError, get_tool

from .payloads import ARXIV_FEED, HF_CARD, HF_DATASETS, OPENALEX_WORKS


async def call(name, args, ctx=None):
    return await get_tool(name).handler(ctx, args)


# ---------------------------------------------------------------- Hugging Face


@respx.mock
async def test_search_hf_datasets_maps_fields():
    route = respx.get("https://huggingface.co/api/datasets").respond(200, json=HF_DATASETS)
    out = await call("search_hf_datasets", {"query": "imdb sentiment", "limit": 50})
    params = route.calls.last.request.url.params
    assert params["search"] == "imdb sentiment" and params["limit"] == "20" and params["full"] == "true"
    assert params["sort"] == "downloads"
    first, second = out.output["datasets"]
    assert first["id"] == "stanfordnlp/imdb"
    assert first["url"] == "https://huggingface.co/datasets/stanfordnlp/imdb"
    assert first["license"] == "other"
    assert first["size_category"] == "100K<n<1M"
    assert first["task_categories"] == ["text-classification"]
    assert first["modalities"] == ["text"] and first["languages"] == ["en"]
    assert first["num_examples"] == 50000
    assert first["downloads"] == 133093 and first["likes"] == 556
    assert first["description"].startswith('Dataset Card for "imdb"')
    assert second["license"] == "unknown" and second["name"] == "MoritzLaurer/sentiment_economy_news"


@respx.mock
async def test_search_hf_datasets_errors():
    respx.get("https://huggingface.co/api/datasets").respond(429)
    with pytest.raises(ToolError, match="rate limiting"):
        await call("search_hf_datasets", {"query": "x"})
    respx.get("https://huggingface.co/api/datasets").mock(side_effect=httpx.ConnectTimeout("t"))
    with pytest.raises(ToolError, match="unreachable"):
        await call("search_hf_datasets", {"query": "x"})


@respx.mock
async def test_get_hf_dataset_card():
    respx.get("https://huggingface.co/datasets/stanfordnlp/imdb/raw/main/README.md").respond(
        200, text=HF_CARD
    )
    out = await call(
        "get_hf_dataset_card", {"dataset_id": "https://huggingface.co/datasets/stanfordnlp/imdb"}
    )
    assert "license:" in out.output["metadata_yaml"]
    assert out.output["card"].startswith('# Dataset Card for "imdb"')
    assert out.output["truncated"] is False


@respx.mock
async def test_get_hf_dataset_card_missing_and_invalid():
    respx.get("https://huggingface.co/datasets/nobody/nothing/raw/main/README.md").respond(401)
    with pytest.raises(ToolError, match="No dataset card"):
        await call("get_hf_dataset_card", {"dataset_id": "nobody/nothing"})
    with pytest.raises(ToolError, match="not a valid"):
        await call("get_hf_dataset_card", {"dataset_id": "../../etc/passwd"})


# ---------------------------------------------------------------- OpenAlex + arXiv


def test_reconstruct_abstract_orders_words_and_trims():
    inverted = {"world": [1, 3], "hello": [0, 2]}
    assert papers.reconstruct_abstract(inverted) == "hello world hello world"
    assert papers.reconstruct_abstract(None) == ""
    long = {f"w{i}": [i] for i in range(400)}
    assert len(papers.reconstruct_abstract(long, limit=100)) <= 100


@respx.mock
async def test_search_papers_openalex():
    route = respx.get("https://api.openalex.org/works").respond(200, json=OPENALEX_WORKS)
    out = await call("search_papers", {"query": "sentiment transformers", "from_year": 2020})
    params = route.calls.last.request.url.params
    assert params["filter"] == "from_publication_date:2020-01-01"
    assert "mailto" not in params
    first, second = out.output["papers"]
    assert first["title"].startswith("Optimal architecture")
    assert first["venue"] == "Scientific Reports" and first["year"] == 2025 and first["cited_by_count"] == 14
    assert first["url"] == "https://doi.org/10.1038/s41598-025-22064-5"
    assert first["abstract"] == "Sentiment analysis is hard."
    assert first["authors"] == "Wiam Saidi, Second Author"
    assert second["url"] == "https://example.org/paper"
    assert second["venue"] == "Proceedings of ACL 2021 (Short Papers)"  # source is null for many ACL works
    assert second["authors"].endswith("et al.")


@respx.mock
async def test_search_papers_rate_limited():
    respx.get("https://api.openalex.org/works").respond(429)
    with pytest.raises(ToolError, match="rate limiting"):
        await call("search_papers", {"query": "x"})


@respx.mock
async def test_search_arxiv_parses_atom(monkeypatch):
    monkeypatch.setattr(papers, "ARXIV_RETRY_DELAY", 0)
    route = respx.get("https://export.arxiv.org/api/query")
    route.side_effect = [httpx.Response(429), httpx.Response(200, text=ARXIV_FEED)]
    out = await call("search_arxiv", {"query": "sentiment twitter"})
    assert route.call_count == 2  # retried once after 429
    assert route.calls.last.request.url.params["search_query"] == "all:sentiment AND all:twitter"
    (paper,) = out.output["papers"]
    assert paper["title"] == "SemEval-2015 Task 10: Sentiment Analysis in Twitter"
    assert paper["url"] == "https://arxiv.org/abs/1912.02387v1"
    assert paper["pdf_url"] == "https://arxiv.org/pdf/1912.02387v1"
    assert paper["year"] == 2019 and paper["primary_category"] == "cs.CL"
    assert paper["authors"] == "Sara Rosenthal, Saif M Mohammad"
    assert "\n" not in paper["abstract"]


@respx.mock
async def test_search_arxiv_gives_up_after_second_429(monkeypatch):
    monkeypatch.setattr(papers, "ARXIV_RETRY_DELAY", 0)
    respx.get("https://export.arxiv.org/api/query").respond(429)
    with pytest.raises(ToolError, match="rate limiting"):
        await call("search_arxiv", {"query": "x"})
    with pytest.raises(ToolError, match="at least one word"):
        await call("search_arxiv", {"query": "!!"})
