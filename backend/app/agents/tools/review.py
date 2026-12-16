"""Reviewer tools: read a submission, record one checklist assessment, finalise the review.

The overall score is computed here from the item scores and checklist weights; the model's arithmetic is
never used.

Called by: the reviewer agent (read_submission, assess_item, finalize_review).
Calls: app.agents.tools.evidence (priors), app.agents.tools.github, app.models.
"""

from __future__ import annotations

import re
from typing import Any

import httpx
from sqlmodel import col, select

from app.agents.tools.github import inspect_repo
from app.agents.tools.project import applicable_items
from app.agents.tools.registry import (
    ToolContext,
    ToolError,
    ToolOutput,
    array,
    integer,
    number,
    obj,
    string,
    tool,
)
from app.models import Checklist, Health, Review, Submission

DEFAULT_CHUNK = 12000
MAX_CHUNK = 30000
ITEM_STATUSES = ["met", "partial", "missing", "na"]
VERDICTS = ["Ready", "Needs work", "At risk"]
SCHEDULE_STATUSES = [h.value for h in Health]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def weighted_score(
    assessed: list[dict[str, Any]],
    checklist_items: list[dict[str, Any]],
    applicable_ids: set[str] | None = None,
) -> float:
    """Weighted mean of item scores on a 0-100 scale. 'na' items, unknown ids and items that do not apply
    to the submission's stage are left out."""
    weights = {
        i["id"]: float(i.get("weight", 1) or 0)
        for i in checklist_items
        if applicable_ids is None or i["id"] in applicable_ids
    }
    total_weight = 0.0
    total = 0.0
    for item in assessed:
        if item.get("status") == "na" or item.get("item_id") not in weights:
            continue
        weight = weights[item["item_id"]]
        total_weight += weight
        total += weight * float(item.get("score", 0))
    return round(100 * total / total_weight, 1) if total_weight else 0.0


def _submission_for(ctx: ToolContext, submission_id: int | None) -> Submission:
    project = ctx.require_project()
    sid = submission_id or ctx.extra.get("submission_id")
    if sid:
        submission = ctx.session.get(Submission, sid)
    else:
        submission = ctx.session.exec(
            select(Submission).where(Submission.project_id == project.id).order_by(col(Submission.id).desc())
        ).first()
    if submission is None or submission.project_id != project.id:
        raise ToolError("No such submission for this project.")
    return submission


def _active_review(ctx: ToolContext) -> tuple[Review, Checklist]:
    review_id = ctx.extra.get("review_id")
    review = ctx.session.get(Review, review_id) if review_id else None
    if review is None:
        raise ToolError(
            "There is no review in progress; assessments can only be recorded during a review run."
        )
    checklist = ctx.session.get(Checklist, review.checklist_id)
    if checklist is None:
        raise ToolError("The review's checklist no longer exists.")
    if review.status != "running":
        raise ToolError(f"This review is already {review.status}; it can no longer be changed.")
    return review, checklist


@tool(
    "read_submission",
    "Read the submission under review. Text and PDF submissions are returned in chunks (use offset/limit to "
    "page through long documents; next_offset tells you where to continue). GitHub submissions return the "
    "repository inspection instead. Omit submission_id to read the submission being reviewed.",
    obj(
        {
            "submission_id": integer("Submission id; defaults to the one under review."),
            "offset": integer("Character offset to start from (default 0)."),
            "limit": integer(f"Characters to return (default {DEFAULT_CHUNK}, max {MAX_CHUNK})."),
        },
        required=[],
    ),
)
async def read_submission(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    submission = _submission_for(ctx, args.get("submission_id"))
    header = {
        "submission_id": submission.id,
        "kind": submission.kind,
        "title": submission.title,
        "stage": submission.stage,
        "url": submission.url,
        "submitted_at": submission.created_at.isoformat(),
    }
    is_github = submission.kind == "github" or (submission.url or "").startswith(("https://github.com/",))
    if is_github and not submission.text:
        if not submission.url:
            raise ToolError("This GitHub submission has no URL.")
        try:
            repo = await inspect_repo(submission.url, ctx.project.start_date if ctx.project else None)
        except httpx.HTTPError as exc:
            raise ToolError(f"GitHub is unreachable: {type(exc).__name__}") from exc
        return ToolOutput({**header, "repository": repo}, f"GitHub repo {repo['repo']['full_name']}")
    text = submission.text or ""
    offset = max(int(args.get("offset") or 0), 0)
    limit = min(max(int(args.get("limit") or DEFAULT_CHUNK), 500), MAX_CHUNK)
    chunk = text[offset : offset + limit]
    next_offset = offset + limit if offset + limit < len(text) else None
    output = {**header, "total_chars": len(text), "offset": offset, "next_offset": next_offset, "text": chunk}
    if not text:
        output["note"] = "This submission has no extracted text (for example a bare link)."
    return ToolOutput(output, f"chars {offset}-{offset + len(chunk)} of {len(text)}")


# The prior stored with each assessed item: its label and inputs, plus the configured formula (variant,
# weights, thresholds) so the report shows the formula that produced the signal.
STORED_PRIOR_KEYS = (
    "label",
    "signal",
    "similarity",
    "coverage",
    "best_marker",
    "variant",
    "weights",
    "met_at",
    "missing_below",
)


@tool(
    "assess_item",
    "Record your assessment of ONE checklist item for the review in progress (call once per item; calling "
    "again for the same item replaces it). status: met | partial | missing | na. score 0-1. evidence must be "
    "a short verbatim quote from the submission (or a concrete repo fact such as a file path or commit) - "
    "required for met and partial. feedback: one or two actionable sentences.",
    obj(
        {
            "item_id": string("Checklist item id from get_checklist."),
            "status": string("Assessment.", ITEM_STATUSES),
            "score": number("0 to 1 (missing is always 0)."),
            "evidence": string("Verbatim quote or concrete fact; empty only for missing/na."),
            "feedback": string("Actionable feedback for the team."),
        }
    ),
)
async def assess_item(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    review, checklist = _active_review(ctx)
    items = {i["id"]: i for i in checklist.items}
    item = items.get(args["item_id"])
    if item is None:
        raise ToolError(f"Unknown checklist item '{args['item_id']}'. Valid ids: {', '.join(items)}")
    status = args["status"]
    score = float(args["score"])
    if not 0 <= score <= 1:
        raise ToolError("score must be between 0 and 1")
    evidence = args["evidence"].strip()
    submission = ctx.session.get(Submission, review.submission_id)
    stage = submission.stage if submission else None
    applicable = item["id"] in {i["id"] for i in applicable_items(checklist, stage)}
    if not applicable:
        status = "na"  # the item belongs to another stage; it must not lower (or raise) the score
    if status in ("met", "partial") and not evidence:
        raise ToolError("evidence is required for met and partial: quote the submission or cite a repo fact")
    if status in ("missing", "na"):
        score = 0.0
    evidence_verified = None
    if evidence and submission is not None and submission.text:
        evidence_verified = _norm(evidence.strip("\"'“”")) in _norm(submission.text)
    record = {
        "item_id": item["id"],
        "title": item.get("title", item["id"]),
        "status": status,
        "score": round(score, 3),
        "evidence": evidence,
        "evidence_verified": evidence_verified,
        "feedback": args["feedback"].strip(),
    }
    from app.agents.tools.evidence import priors_for  # local import: keeps tool modules acyclic

    prior = (await priors_for(ctx, checklist)).get(item["id"])
    if prior is not None:
        record["prior"] = {k: prior[k] for k in STORED_PRIOR_KEYS}
    from app.ml.settings import get_ml_settings

    # The stored record keeps the prior for the report and the evals; the agent sees it only when the prior
    # is shown in the checklist, so the "prior hidden" condition is not anchored through this reply either.
    shown = (
        record if get_ml_settings().prior_in_checklist else {k: v for k, v in record.items() if k != "prior"}
    )
    review.items = [i for i in review.items if i.get("item_id") != item["id"]] + [record]
    ctx.session.add(review)
    ctx.session.commit()
    assessed = {i["item_id"] for i in review.items}
    remaining = [i["id"] for i in checklist.items if i["id"] not in assessed]
    note = None
    if not applicable:
        note = f"Item {item['id']} does not apply to the {stage} stage, so it was recorded as na."
    elif evidence_verified is False:
        note = "The evidence was not found verbatim in the submission text; quote it exactly."
    return ToolOutput(
        {"recorded": shown, "remaining_items": remaining, "note": note},
        f"{item['id']}: {status} ({score:.2f})",
    )


@tool(
    "finalize_review",
    "Finish the review after every applicable checklist item has been assessed. The overall score is "
    "computed by the system from your item scores and the checklist weights. Give a short summary, a "
    "verdict, 2-4 strengths, 3-5 concrete next actions and the schedule status compared with the plan.",
    obj(
        {
            "summary": string("3-5 sentence overview of the submission."),
            "verdict": string("Overall verdict.", VERDICTS),
            "strengths": array(string("A strength."), "What the team did well."),
            "next_actions": array(string("An action."), "Prioritised, concrete next steps."),
            "schedule_status": string("Progress against the milestone plan.", SCHEDULE_STATUSES),
        }
    ),
)
async def finalize_review(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    review, checklist = _active_review(ctx)
    submission = ctx.session.get(Submission, review.submission_id)
    stage = submission.stage if submission else None
    needed = [i["id"] for i in applicable_items(checklist, stage)]
    assessed = {i["item_id"] for i in review.items}
    missing = [i for i in needed if i not in assessed]
    if missing:
        raise ToolError(f"Assess these applicable items first with assess_item: {', '.join(missing)}")
    if not args["summary"].strip():
        raise ToolError("summary must not be empty")
    review.overall_score = weighted_score(review.items, checklist.items, set(needed))
    review.summary = args["summary"].strip()
    review.verdict = args["verdict"]
    review.strengths = [s.strip() for s in args["strengths"] if s.strip()]
    review.next_actions = [s.strip() for s in args["next_actions"] if s.strip()]
    review.schedule_status = Health(args["schedule_status"])
    review.status = "done"
    ctx.session.add(review)
    ctx.session.commit()
    ctx.state["review_finalized"] = True
    output = {
        "review_id": review.id,
        "overall_score": review.overall_score,
        "verdict": review.verdict,
        "items_assessed": len(review.items),
    }
    return ToolOutput(output, f"score {review.overall_score}/100, {review.verdict}")
