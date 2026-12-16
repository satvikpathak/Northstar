"""Hugging Face Hub dataset search and dataset cards (public API, optional token)."""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, integer, obj, string, tool
from app.agents.tools.web import http_client
from app.config import get_settings

HF_BASE = "https://huggingface.co"
DATASET_ID_RE = re.compile(r"^[A-Za-z0-9][\w.-]*(/[\w.-]+)?$")
CARD_LIMIT = 6000


def _headers() -> dict[str, str]:
    token = get_settings().hf_token
    return {"Authorization": f"Bearer {token}"} if token else {}


def _tag_values(tags: list[str], prefix: str) -> list[str]:
    return [t.split(":", 1)[1] for t in tags if t.startswith(prefix + ":")]


def map_dataset(raw: dict[str, Any]) -> dict[str, Any]:
    """Flatten one /api/datasets item (full=true) into what the agent needs to judge fit."""
    tags = [t for t in raw.get("tags") or [] if isinstance(t, str)]
    card = raw.get("cardData") or {}
    licenses = _tag_values(tags, "license")
    if not licenses:
        card_license = card.get("license")
        licenses = (
            card_license if isinstance(card_license, list) else ([card_license] if card_license else [])
        )
    description = re.sub(r"\s+", " ", raw.get("description") or "").strip()
    dataset_id = raw.get("id") or raw.get("_id") or ""
    info = card.get("dataset_info") if isinstance(card.get("dataset_info"), dict) else {}
    examples = sum(int(s.get("num_examples") or 0) for s in info.get("splits") or [] if isinstance(s, dict))
    return {
        "id": dataset_id,
        "name": card.get("pretty_name") or dataset_id,
        "url": f"{HF_BASE}/datasets/{dataset_id}",
        "downloads": raw.get("downloads", 0),
        "likes": raw.get("likes", 0),
        "license": ", ".join(str(x) for x in licenses) or "unknown",
        "size_category": ", ".join(_tag_values(tags, "size_categories")) or "unknown",
        "num_examples": examples or None,
        "task_categories": _tag_values(tags, "task_categories"),
        "modalities": _tag_values(tags, "modality"),
        "languages": _tag_values(tags, "language"),
        "formats": _tag_values(tags, "format"),
        "gated": bool(raw.get("gated")),
        "last_modified": raw.get("lastModified"),
        "description": description[:400],
    }


@tool(
    "search_hf_datasets",
    "Search the Hugging Face Hub for datasets (sorted by downloads). Returns id, url, downloads, likes, "
    "license, size category, task categories, modalities, languages and a short description for each hit. "
    "Use short keyword queries (2-4 words); try a few phrasings if the first search is thin.",
    obj(
        {
            "query": string("Keywords, e.g. 'product review sentiment'."),
            "limit": integer("How many results (1-20, default 8)."),
        },
        required=["query"],
    ),
)
async def search_hf_datasets(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    query = args["query"].strip()
    if not query:
        raise ToolError("query must not be empty")
    limit = min(max(int(args.get("limit") or 8), 1), 20)
    params = {"search": query, "limit": limit, "full": "true", "sort": "downloads", "direction": "-1"}
    try:
        async with http_client(headers=_headers()) as client:
            response = await client.get(f"{HF_BASE}/api/datasets", params=params)
    except httpx.HTTPError as exc:
        raise ToolError(f"Hugging Face Hub is unreachable: {type(exc).__name__}") from exc
    if response.status_code == 429:
        raise ToolError("Hugging Face Hub is rate limiting requests; try again shortly.")
    if response.status_code != 200:
        raise ToolError(f"Hugging Face Hub returned HTTP {response.status_code}")
    items = [map_dataset(d) for d in response.json() if isinstance(d, dict)]
    return ToolOutput(
        {"query": query, "count": len(items), "datasets": items}, f"{len(items)} datasets for '{query}'"
    )


def split_front_matter(text: str) -> tuple[str, str]:
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            return text[3:end].strip(), text[end + 4 :].lstrip("-\n").strip()
    return "", text.strip()


@tool(
    "get_hf_dataset_card",
    "Read a Hugging Face dataset card (README): YAML metadata (license, size, tasks) and the card text, "
    "trimmed. Use it to confirm licence, size, labels and intended use before recommending a dataset.",
    obj({"dataset_id": string("Hub id such as 'stanfordnlp/imdb'.")}),
)
async def get_hf_dataset_card(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    dataset_id = args["dataset_id"].strip().removeprefix(f"{HF_BASE}/datasets/").strip("/")
    if not DATASET_ID_RE.match(dataset_id):
        raise ToolError(f"'{dataset_id}' is not a valid Hugging Face dataset id")
    url = f"{HF_BASE}/datasets/{dataset_id}/raw/main/README.md"
    try:
        async with http_client(headers=_headers(), follow_redirects=True) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise ToolError(f"Hugging Face Hub is unreachable: {type(exc).__name__}") from exc
    if response.status_code in (401, 403, 404):
        raise ToolError(f"No dataset card found for {dataset_id} (the dataset is missing, private or gated).")
    if response.status_code != 200:
        raise ToolError(f"Hugging Face Hub returned HTTP {response.status_code}")
    front, body = split_front_matter(response.text)
    output = {
        "dataset_id": dataset_id,
        "url": f"{HF_BASE}/datasets/{dataset_id}",
        "metadata_yaml": front[:2000],
        "card": body[:CARD_LIMIT],
        "truncated": len(body) > CARD_LIMIT,
    }
    return ToolOutput(output, f"card for {dataset_id} ({len(body)} chars)")
