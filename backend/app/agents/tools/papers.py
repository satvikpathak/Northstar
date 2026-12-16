"""Prior-work search: OpenAlex works API and the arXiv Atom API."""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, integer, obj, string, tool
from app.agents.tools.web import http_client

OPENALEX_WORKS = "https://api.openalex.org/works"
ARXIV_QUERY = "https://export.arxiv.org/api/query"
ABSTRACT_LIMIT = 800
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"
ARXIV_RETRY_DELAY = 3.0  # arXiv asks clients to wait 3 s between requests


def paper_key(url_or_doi: str) -> str:
    """One spelling per work: lower case, https, doi: for DOIs, no arXiv version or trailing slash."""
    key = (url_or_doi or "").strip().lower().rstrip("/")
    key = re.sub(r"^https?://(dx\.)?doi\.org/", "doi:", key)
    key = re.sub(r"^(doi:)?(10\.\d{4,9}/\S+)$", r"doi:\2", key)
    key = re.sub(r"^http://", "https://", key)
    return re.sub(r"(arxiv\.org/(abs|pdf)/[^/]+?)v\d+$", r"\1", key)


def remember_abstracts(ctx: ToolContext | None, works: list[dict[str, Any]]) -> None:
    """Keep each result's abstract in the run state, so save_paper can store the real abstract."""
    if ctx is None:
        return
    seen = ctx.state.setdefault("paper_abstracts", {})
    for work in works:
        if not work.get("abstract"):
            continue
        for ref in (work.get("url"), work.get("doi"), work.get("openalex_id")):
            if ref:
                seen[paper_key(ref)] = work["abstract"]
        if work.get("title"):
            seen["title:" + work["title"].strip().lower()] = work["abstract"]


def recalled_abstract(ctx: ToolContext | None, url: str, title: str) -> str:
    """The abstract a search in this run returned for this URL/DOI (or exact title); empty if none."""
    seen = (ctx.state.get("paper_abstracts") if ctx is not None else None) or {}
    return seen.get(paper_key(url)) or seen.get("title:" + title.strip().lower()) or ""


def reconstruct_abstract(inverted: dict[str, list[int]] | None, limit: int = ABSTRACT_LIMIT) -> str:
    """OpenAlex stores abstracts as {word: [positions]}; rebuild the text and trim it."""
    if not inverted:
        return ""
    positions: list[tuple[int, str]] = [(pos, word) for word, poss in inverted.items() for pos in poss]
    text = " ".join(word for _, word in sorted(positions))
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def map_work(work: dict[str, Any]) -> dict[str, Any]:
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    authors = [
        (a.get("author") or {}).get("display_name")
        for a in work.get("authorships") or []
        if (a.get("author") or {}).get("display_name")
    ]
    author_text = ", ".join(authors[:5]) + (" et al." if len(authors) > 5 else "")
    doi = work.get("doi")
    url = doi or location.get("landing_page_url") or work.get("id")
    return {
        "title": work.get("display_name") or work.get("title") or "",
        "year": work.get("publication_year"),
        "venue": source.get("display_name") or location.get("raw_source_name") or "",
        "authors": author_text,
        "cited_by_count": work.get("cited_by_count", 0),
        "doi": doi,
        "url": url,
        "pdf_url": location.get("pdf_url"),
        "open_access": bool((work.get("open_access") or {}).get("is_oa")),
        "openalex_id": work.get("id"),
        "abstract": reconstruct_abstract(work.get("abstract_inverted_index")),
    }


@tool(
    "search_papers",
    "Search published research (OpenAlex) for prior work. Returns title, year, venue, authors, citation "
    "count, DOI/URL and a trimmed abstract. Use focused keyword queries; set from_year to find recent work.",
    obj(
        {
            "query": string("Keywords, e.g. 'aspect based sentiment analysis reviews'."),
            "limit": integer("How many results (1-15, default 8)."),
            "from_year": integer("Only works published in or after this year."),
        },
        required=["query"],
    ),
)
async def search_papers(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    query = args["query"].strip()
    if not query:
        raise ToolError("query must not be empty")
    limit = min(max(int(args.get("limit") or 8), 1), 15)
    params: dict[str, Any] = {"search": query, "per-page": limit}
    if args.get("from_year"):
        year = int(args["from_year"])
        if not 1900 <= year <= 2100:
            raise ToolError("from_year must be a four-digit year")
        params["filter"] = f"from_publication_date:{year}-01-01"
    try:
        async with http_client(follow_redirects=True) as client:
            response = await client.get(OPENALEX_WORKS, params=params)
    except httpx.HTTPError as exc:
        raise ToolError(f"OpenAlex is unreachable: {type(exc).__name__}") from exc
    if response.status_code == 429:
        raise ToolError("OpenAlex is rate limiting requests (daily free budget); try search_arxiv instead.")
    if response.status_code != 200:
        raise ToolError(f"OpenAlex returned HTTP {response.status_code}")
    works = [map_work(w) for w in response.json().get("results", [])]
    remember_abstracts(ctx, works)
    return ToolOutput(
        {"query": query, "count": len(works), "papers": works}, f"{len(works)} papers for '{query}'"
    )


def build_arxiv_query(query: str) -> str:
    words = re.findall(r"[\w-]+", query)[:8]
    if not words:
        raise ToolError("query must contain at least one word")
    return " AND ".join(f"all:{w}" for w in words)


def parse_arxiv_feed(xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ToolError("arXiv returned malformed XML") from exc
    entries = []
    for entry in root.findall(f"{ATOM}entry"):
        abs_url = entry.findtext(f"{ATOM}id", "").strip()
        pdf_url = None
        for link in entry.findall(f"{ATOM}link"):
            if link.get("rel") == "alternate":
                abs_url = link.get("href", abs_url)
            if link.get("title") == "pdf":
                pdf_url = link.get("href")
        summary = re.sub(r"\s+", " ", entry.findtext(f"{ATOM}summary", "")).strip()
        published = entry.findtext(f"{ATOM}published", "")
        primary = entry.find(f"{ARXIV_NS}primary_category")
        authors = [a.findtext(f"{ATOM}name", "").strip() for a in entry.findall(f"{ATOM}author")]
        entries.append(
            {
                "title": re.sub(r"\s+", " ", entry.findtext(f"{ATOM}title", "")).strip(),
                "year": int(published[:4]) if published[:4].isdigit() else None,
                "published": published[:10],
                "authors": ", ".join(authors[:5]) + (" et al." if len(authors) > 5 else ""),
                "url": abs_url,
                "pdf_url": pdf_url,
                "primary_category": primary.get("term") if primary is not None else None,
                "journal_ref": entry.findtext(f"{ARXIV_NS}journal_ref"),
                "abstract": summary
                if len(summary) <= ABSTRACT_LIMIT
                else summary[: ABSTRACT_LIMIT - 1] + "…",
            }
        )
    return entries


@tool(
    "search_arxiv",
    "Search arXiv preprints (titles, authors, abstracts). Good for very recent ML/CS work that OpenAlex may "
    "not have indexed yet. Returns title, year, authors, abs/pdf URLs, category and a trimmed abstract.",
    obj(
        {
            "query": string("Keywords; every word must match, so keep it to 2-5 words."),
            "limit": integer("How many results (1-15, default 6)."),
        },
        required=["query"],
    ),
)
async def search_arxiv(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    query = args["query"].strip()
    limit = min(max(int(args.get("limit") or 6), 1), 15)
    params = {"search_query": build_arxiv_query(query), "max_results": limit, "sortBy": "relevance"}
    response = None
    try:
        async with http_client(timeout=20.0, follow_redirects=True) as client:
            for attempt in range(2):
                response = await client.get(ARXIV_QUERY, params=params)
                if response.status_code != 429 or attempt == 1:
                    break
                await asyncio.sleep(ARXIV_RETRY_DELAY)
    except httpx.HTTPError as exc:
        raise ToolError(f"arXiv is unreachable: {type(exc).__name__}") from exc
    assert response is not None
    if response.status_code == 429:
        raise ToolError("arXiv is rate limiting requests; wait a few seconds or use search_papers.")
    if response.status_code != 200:
        raise ToolError(f"arXiv returned HTTP {response.status_code}")
    papers = parse_arxiv_feed(response.text)
    remember_abstracts(ctx, papers)
    return ToolOutput({"query": query, "count": len(papers), "papers": papers}, f"{len(papers)} arXiv papers")
