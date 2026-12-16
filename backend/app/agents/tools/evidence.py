"""Reviewer tool backed by the local ML layer: semantic evidence retrieval over the submission, and the
checklist pre-classifier priors that get_checklist and assess_item attach to each item.

Called by: the reviewer agent (tool find_evidence); app.agents.tools.review and .project (checklist priors).
Calls: app.ml.evidence (search), app.ml.prior, app.ml.encoder, app.ml.settings.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import numpy as np
from sqlmodel import col, select

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, integer, obj, string, tool
from app.ml import prior as ml_prior
from app.ml.chunking import chunk_text
from app.ml.encoder import estimate_tokens
from app.ml.evidence import IndexedChunks, build_index, index_submission, search
from app.ml.runner import in_session, run_ml
from app.ml.settings import get_ml_settings
from app.ml.warmup import wait_for_model
from app.models import Checklist, Submission

MODEL_LOADING = "The embedding model is still loading"

log = logging.getLogger(__name__)

# The passage cap and the characters shown per passage are ml_evidence_max_top_k / ml_evidence_max_chunk_chars
# in app/config.py.


def _submission(ctx: ToolContext) -> Submission:
    project = ctx.require_project()
    sid = ctx.extra.get("submission_id")
    if sid:
        submission = ctx.session.get(Submission, sid)
    else:
        submission = ctx.session.exec(
            select(Submission).where(Submission.project_id == project.id).order_by(col(Submission.id).desc())
        ).first()
    if submission is None or submission.project_id != project.id:
        raise ToolError("No such submission for this project.")
    return submission


def _index_by_id(session, submission_id: int) -> IndexedChunks:
    submission = session.get(Submission, submission_id)
    if submission is None:  # deleted while the run was going
        return build_index([], np.zeros((0, 1), np.float32))
    return index_submission(session, submission)


async def model_ready() -> bool:
    """Wait briefly (off the event loop) for the start-up warm-up; False while the model is still loading."""
    return await asyncio.to_thread(wait_for_model, get_ml_settings().model_wait_seconds)


def keyword_index(submission: Submission) -> IndexedChunks:
    """Chunks with BM25 only (no vectors): used while the embedding model is still loading."""
    settings = get_ml_settings()
    chunks = chunk_text(
        submission.text or "",
        settings.chunk_words,
        settings.chunk_overlap_words,
        count_tokens=estimate_tokens,
        max_tokens=settings.chunk_max_tokens,
    )
    return build_index(chunks, np.zeros((len(chunks), 1), np.float32))


async def submission_index(ctx: ToolContext, submission: Submission) -> IndexedChunks:
    """The submission's chunk index, built once per run in the ML thread pool (never on the event loop)."""
    cached = ctx.state.get("evidence_index")
    if cached and cached[0] == submission.id:
        return cached[1]
    index = await run_ml(in_session, ctx.session.get_bind(), _index_by_id, submission.id)
    ctx.state["evidence_index"] = (submission.id, index)
    return index


async def priors_for(ctx: ToolContext, checklist: Checklist) -> dict[str, dict[str, Any]]:
    """{item_id: prior} for the submission under review; empty when there is no text or the model fails."""
    sid = ctx.extra.get("submission_id")
    cached = ctx.state.get("ml_priors")
    if cached and cached[0] == (sid, checklist.id):
        return cached[1]
    result: dict[str, dict[str, Any]] = {}
    submission = ctx.session.get(Submission, sid) if sid else None
    if submission is not None and (submission.text or "").strip():
        if not await model_ready():
            return {}  # not cached: the next call tries again once the model is ready
        try:
            index = await submission_index(ctx, submission)
            for row in await run_ml(ml_prior.classify, list(checklist.items), index):
                result[str(row["item_id"])] = {
                    "label": row["label"],
                    "signal": row["signal"],
                    "similarity": row["similarity"],
                    "coverage": row["coverage"],
                    "best_marker": row["best_marker"],
                    "keywords_missing": row["keywords_missing"],
                    # the configured formula, so the UI shows the one that produced this signal
                    "variant": row["variant"],
                    "weights": row["weights"],
                    "met_at": row["met_at"],
                    "missing_below": row["missing_below"],
                }
        except Exception:  # noqa: BLE001 - the prior is a hint; the review must go on without it
            log.exception("Checklist prior failed for submission %s", sid)
            ctx.session.rollback()
            result = {}
    ctx.state["ml_priors"] = ((sid, checklist.id), result)
    return result


@tool(
    "find_evidence",
    "Semantic search inside the submission under review: returns the top_k passages (about 150 words "
    "each) that best match the query, with page/section markers and match scores. Use one focused query "
    "per checklist item (for example the item's title plus what its evidence rule asks for) instead of "
    "reading the whole document; quote evidence verbatim from the returned text.",
    obj(
        {
            "query": string("What to look for, e.g. 'baseline model results compared with the main model'."),
            "top_k": integer(
                f"How many passages (1-{get_ml_settings().evidence_max_top_k}); leave it out for the "
                "configured default."
            ),
        },
        required=["query"],
    ),
)
async def find_evidence(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    query = args["query"].strip()
    if not query:
        raise ToolError("query must not be empty")
    settings = get_ml_settings()
    top_k = min(max(int(args.get("top_k") or settings.evidence_top_k), 1), settings.evidence_max_top_k)
    submission = _submission(ctx)
    if not (submission.text or "").strip():
        raise ToolError(
            "This submission has no text to search (for example a GitHub repository or a bare link); "
            "use read_submission instead."
        )
    if await model_ready():
        index = await submission_index(ctx, submission)
        hits = await run_ml(search, index, query, top_k)
        retrieval, note = "hybrid", None
    else:
        cached = ctx.state.get("keyword_index")
        if cached and cached[0] == submission.id:
            index = cached[1]
        else:  # chunking a long text is CPU work: keep it off the event loop too
            index = await run_ml(keyword_index, submission)
            ctx.state["keyword_index"] = (submission.id, index)
        hits = await run_ml(search, index, query, top_k, w_semantic=0.0)
        retrieval = "bm25_only"
        note = f"{MODEL_LOADING}, so passages are ranked by keyword match (BM25) only."
    for hit in hits:
        if len(hit["text"]) > settings.evidence_max_chunk_chars:
            hit["text"] = hit["text"][: settings.evidence_max_chunk_chars] + " …"
    output = {
        "submission_id": submission.id,
        "query": query,
        "chunks_indexed": len(index.chunks),
        "retrieval": retrieval,
        "results": hits,
    }
    if note:
        output["note"] = note
    best = hits[0]["marker"] if hits else "nothing"
    return ToolOutput(output, f"{len(hits)} passages for '{query[:40]}', best {best}")
