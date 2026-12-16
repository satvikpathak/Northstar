"""Write tools for the project's reading list: dataset candidates and papers (deduplicated by URL).

Called by: the datasets agent (save_dataset_candidate, save_paper).
Calls: app.agents.tools.web (link check), app.ml.service (rescore_off_loop), app.models.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from sqlmodel import select

from app.agents.tools.papers import recalled_abstract
from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, integer, obj, string, tool
from app.agents.tools.web import verify_url
from app.ml.models import MLScore
from app.ml.service import rescore_off_loop
from app.models import DatasetCandidate, Paper

DATASET_SOURCES = ["huggingface", "kaggle", "uci", "zenodo", "web", "other"]


def _check_http_url(url: str) -> str:
    url = url.strip()
    if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).netloc:
        raise ToolError(f"'{url}' is not an absolute http(s) URL")
    return url


@tool(
    "save_dataset_candidate",
    "Save a dataset to the project's dataset shortlist (status 'suggested'). The link is verified first and "
    "the dataset is NOT saved if it does not resolve. Saving the same URL again updates the entry. Only save "
    "datasets you found with a search tool; record licence and size exactly as the source states them. "
    "The stored fit_score is the system's hybrid ranking score (semantic similarity to the project, BM25 "
    "and metadata priors); your fit_score is kept alongside it for comparison.",
    obj(
        {
            "source": string("Where the dataset is hosted.", DATASET_SOURCES),
            "name": string("Dataset name."),
            "url": string("Dataset page URL exactly as returned by a tool."),
            "license": string("Licence as stated by the source, or 'unknown'."),
            "size": string("Size as stated, e.g. '50K reviews, 80 MB' or 'unknown'."),
            "modality": string("e.g. text, image, tabular, audio, time-series."),
            "description": string("One or two sentences on what it contains."),
            "fit_score": integer("0-100: how well it fits this project's objectives."),
            "rationale": string("Why it fits and any caveats (licence, size, labels, bias)."),
            "downloads": integer("Download count from search_hf_datasets, if the tool returned one."),
        },
        required=[
            "source",
            "name",
            "url",
            "license",
            "size",
            "modality",
            "description",
            "fit_score",
            "rationale",
        ],
    ),
)
async def save_dataset_candidate(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    project = ctx.require_project()
    url = _check_http_url(args["url"])
    fit = int(args["fit_score"])
    if not 0 <= fit <= 100:
        raise ToolError("fit_score must be between 0 and 100")
    check = await verify_url(url)
    if not check["ok"]:
        raise ToolError(
            f"Not saved: the link did not verify ({check.get('status') or check.get('error')}). "
            "Only save datasets whose page you can reach."
        )
    existing = ctx.session.exec(
        select(DatasetCandidate).where(DatasetCandidate.project_id == project.id, DatasetCandidate.url == url)
    ).first()
    row = existing or DatasetCandidate(
        project_id=project.id, source=args["source"], name=args["name"], url=url
    )
    row.source = args["source"]
    row.name = args["name"].strip()[:300]
    row.license = args["license"].strip() or "unknown"
    row.size = args["size"].strip()
    row.modality = args["modality"].strip()
    row.description = args["description"].strip()
    row.fit_score = fit
    row.rationale = args["rationale"].strip()
    row.link_ok = True
    row.verified_at = datetime.now(UTC)
    ctx.session.add(row)
    ctx.session.commit()
    ctx.session.refresh(row)
    downloads = args.get("downloads")
    ranked = await rescore_off_loop(
        ctx.session, project.id, {("dataset", row.id): {"llm_fit_score": fit, "downloads": downloads}}
    )
    ctx.session.refresh(row)
    action = "updated" if existing else "saved"
    output = {"id": row.id, "action": action, "name": row.name, "url": row.url, "link_ok": True}
    if ranked:
        score = ctx.session.exec(
            select(MLScore).where(MLScore.owner_type == "dataset", MLScore.owner_id == row.id)
        ).first()
        output |= {"fit_score": row.fit_score, "your_fit_score": fit}
        if score is not None:
            output["score_components"] = {k: score.components.get(k) for k in ("semantic", "bm25", "prior")}
    return ToolOutput(output, f"{action} dataset {row.name} (fit {row.fit_score})")


@tool(
    "save_paper",
    "Save a paper to the project's related-work list. Saving the same URL again updates it. Only save papers "
    "returned by search_papers or search_arxiv, with their real title, URL, year and venue.",
    obj(
        {
            "title": string("Paper title exactly as returned by the search tool."),
            "url": string("DOI or landing/abs URL from the search tool."),
            "year": integer("Publication year."),
            "venue": string("Journal, conference or 'arXiv'."),
            "authors": string("Authors as returned (may be abbreviated with 'et al.')."),
            "cited_by": integer("Citation count if known."),
            "summary": string("Two-sentence summary based on the abstract."),
            "relevance": string("How this paper helps the project (method, baseline, dataset, evaluation)."),
        },
        required=["title", "url", "venue", "authors", "summary", "relevance"],
    ),
)
async def save_paper(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    project = ctx.require_project()
    url = _check_http_url(args["url"])
    existing = ctx.session.exec(select(Paper).where(Paper.project_id == project.id, Paper.url == url)).first()
    row = existing or Paper(project_id=project.id, title=args["title"], url=url)
    row.title = args["title"].strip()[:500]
    row.year = args.get("year")
    row.venue = args["venue"].strip()
    row.authors = args["authors"].strip()
    row.cited_by = args.get("cited_by")
    row.summary = args["summary"].strip()
    abstract = recalled_abstract(ctx, args["url"], row.title)
    if abstract or not existing:
        row.abstract = abstract  # the authors' text for the ML layer; never the summary
    row.relevance = args["relevance"].strip()
    ctx.session.add(row)
    ctx.session.commit()
    ctx.session.refresh(row)
    await rescore_off_loop(
        ctx.session, project.id, {}
    )  # papers change the candidate set the datasets are ranked in
    action = "updated" if existing else "saved"
    return ToolOutput(
        {"id": row.id, "action": action, "title": row.title}, f"{action} paper {row.title[:60]}"
    )
