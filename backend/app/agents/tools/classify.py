"""classify_project: run ProjectPilot's own trained neural networks on the project text.

Called by: the scope and datasets agents (tool classify_project).
Calls: app.trained_models.service (get_trained_models), app.config.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, obj, string, tool
from app.config import get_settings
from app.trained_models.service import get_trained_models


def project_text(title: str | None, idea: str | None) -> str:
    return ". ".join(part.strip() for part in (title, idea) if part and part.strip())


@tool(
    "classify_project",
    "Classify the project with ProjectPilot's own trained neural networks. Returns (1) the most likely "
    "research areas as arXiv categories and (2) the Hugging Face dataset task types the project needs "
    "(e.g. image-classification), each with a calibrated probability and whether it passes the model's "
    "decision threshold. Use the task types as search terms and filters when looking for datasets.",
    obj({"text": string("Text to classify. Pass an empty string to use the project's title and idea.")}),
)
async def classify_project(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    text = (args.get("text") or "").strip()
    if not text:
        project = ctx.require_project()
        text = project_text(project.title, project.idea)
    if len(text) < 3:
        raise ToolError("There is no project text to classify.")
    models = get_trained_models()
    settings = get_settings()
    output: dict[str, Any] = {}
    for name in ("research_area", "task_types"):
        if models.available(name):
            try:
                result = await asyncio.to_thread(
                    models.classify, name, text[: settings.trained_models_max_chars]
                )
            except Exception as exc:  # noqa: BLE001 - e.g. the embedding model cannot load
                raise ToolError(
                    f"The trained models failed ({type(exc).__name__}); continue without them."
                ) from exc
            output[name] = result["labels"]
    if not output:
        raise ToolError("The trained models are not available on this server; continue without them.")
    areas = ", ".join(x["code"] for x in output.get("research_area", [])[:3])
    tasks = ", ".join(x["code"] for x in output.get("task_types", [])[:3])
    return ToolOutput(output, f"areas: {areas or 'n/a'}; tasks: {tasks or 'n/a'}")
