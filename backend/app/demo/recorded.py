"""Demo mode: replay a recorded real agent run instead of calling a model.

A visitor without their own API key can still press every agent button. The answer they see is a real run of
the same agent on Claude, recorded on a sample project (``recordings.json``, exported by
``scripts/export_recordings.py``), streamed as the same SSE events a live run sends. The stream starts with a
``recorded`` event that names it a "Recorded run" with its original question, model, date and cost, so it is
never shown as a live answer. Nothing is written to the visitor's project, and no model is called.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from functools import lru_cache
from pathlib import Path
from typing import Any

RECORDINGS_PATH = Path(__file__).parent / "recordings.json"
LABEL = "Recorded run"

# Which recording each entry point replays (the top-level runs; children replay inside their parent).
CHAT_RUNS = (1, 7, 8)  # mentor chats; the closest question to the visitor's message is picked
AGENT_RUNS = {"scope": 2, "datasets": 3, "planner": 4, "reviewer": 5, "mentor": 1}

# Pacing, so the replay reads like a live run: text in small pieces, a short pause around each tool step.
TEXT_CHUNK = 48
TEXT_DELAY_S = 0.012
STEP_DELAY_S = 0.12

_WORD = re.compile(r"[a-z0-9]+")


@lru_cache(maxsize=1)
def recordings() -> dict[str, Any]:
    return json.loads(RECORDINGS_PATH.read_text(encoding="utf-8"))


def _run(run_id: int) -> dict[str, Any]:
    return recordings()["runs"][str(run_id)]


def _children(run_id: int) -> list[dict[str, Any]]:
    return sorted(
        (r for r in recordings()["runs"].values() if r["parent_run_id"] == run_id), key=lambda r: r["id"]
    )


def pick_chat(message: str) -> int:
    """The recorded mentor chat whose question shares the most words with ``message`` (the first on a tie)."""
    words = set(_WORD.findall(message.lower()))
    best, best_score = CHAT_RUNS[0], -1
    for run_id in CHAT_RUNS:
        score = len(words & set(_WORD.findall(_run(run_id)["task"].lower())))
        if score > best_score:
            best, best_score = run_id, score
    return best


def _fake_id(run_id: int) -> int:
    """Negative ids: a recorded run can never be mistaken for (or link to) a run in this database."""
    return -(1000 + run_id)


def _total_cost(run_id: int) -> float:
    return _run(run_id)["cost_usd"] + sum(_total_cost(c["id"]) for c in _children(run_id))


def banner(run_id: int) -> dict[str, Any]:
    run = _run(run_id)
    data = recordings()
    return {
        "label": LABEL,
        "agent": run["agent"],
        "question": run["task"],
        "project_title": data["project"]["title"],
        "model": run["model"],
        "recorded_at": run["started_at"],
        "original_cost_usd": round(_total_cost(run_id), 4),
        "note": (
            "No API key is saved for your account, so this is a real run of the same agent, recorded on a "
            "sample project. Nothing was changed in your project and nothing was charged. Add your own "
            "Claude, OpenAI or Gemini key in Settings to run the agents live."
        ),
        "redactions_note": data.get("redactions_note", ""),
    }


async def _pause(seconds: float, pace: bool) -> None:
    if pace and seconds > 0:
        await asyncio.sleep(seconds)


async def _replay_run(run_id: int, pace: bool) -> AsyncIterator[dict[str, Any]]:
    run = _run(run_id)
    rid = _fake_id(run_id)
    parent = _fake_id(run["parent_run_id"]) if run["parent_run_id"] else None
    tag = {"agent": run["agent"], "run_id": rid}
    yield {
        "type": "run_started",
        "data": {"run_id": rid, "agent": run["agent"], "model": run["model"], "parent_run_id": parent},
    }
    step_ids: dict[int, int] = {}
    for index, step in enumerate(run["steps"]):
        kind, payload = step["type"], step["payload"] or {}
        step_id = rid * 1000 - index  # unique and negative, like the run ids
        if kind in ("thinking", "text"):
            text = payload.get("text", "")
            key, field = ("thinking", "text") if kind == "thinking" else ("text", "delta")
            for start in range(0, len(text), TEXT_CHUNK):
                yield {"type": key, "data": {field: text[start : start + TEXT_CHUNK], **tag}}
                await _pause(TEXT_DELAY_S, pace)
        elif kind == "tool_call":
            step_ids[step["id"]] = step_id
            yield {
                "type": "tool_call",
                "data": {"step_id": step_id, "tool": step["tool"], "input": payload.get("input", {}), **tag},
            }
            await _pause(STEP_DELAY_S, pace)
        elif kind == "tool_result":
            call = step_ids.get(payload.get("call_step_id"))
            yield {
                "type": "tool_result",
                "data": {
                    "step_id": call,
                    "tool": step["tool"],
                    "ok": payload.get("ok"),
                    "summary": payload.get("summary"),
                    "output": payload.get("output"),
                    **tag,
                },
            }
            await _pause(STEP_DELAY_S, pace)
        elif kind == "delegate":
            data = {**payload, **tag}
            if data.get("child_run_id"):
                data["child_run_id"] = _fake_id(data["child_run_id"])
            yield {"type": "delegate", "data": data}
            for child in _children(run_id):
                async for event in _replay_run(child["id"], pace):
                    yield event
        elif kind in ("error", "fallback"):
            yield {"type": kind, "data": {**payload, **tag}}
        # "proposal" steps are left out: the recorded proposals belong to the sample project, not to yours.
    yield {
        "type": "usage",
        "data": {
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "cost_usd": 0.0,
            **tag,
        },
    }
    yield {
        "type": "run_finished",
        "data": {
            "run_id": rid,
            "status": run["status"],
            "final_text": run["final_text"],
            "error": run["error"],
            **tag,
        },
    }


async def replay(run_id: int, pace: bool = True) -> AsyncIterator[dict[str, Any]]:
    """The SSE events of recorded run ``run_id`` (and its delegated children) after a ``recorded`` banner."""
    yield {"type": "recorded", "data": banner(run_id)}
    async for event in _replay_run(run_id, pace):
        yield event
