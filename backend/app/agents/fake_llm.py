"""TEST-ONLY scripted stand-in for ``anthropic.AsyncAnthropic``.

Two users:

* The backend tests build ``FakeAnthropic(turn(...), turn(...))`` with an exact list of turns
  (re-exported from ``tests/agents/fakes.py``).
* ``LLM_FAKE=1`` installs ``DemoScriptClient`` at startup so the whole product (streaming UI, delegation,
  proposals, reviews) can be exercised end to end without an Anthropic API key. It picks each turn from
  the request itself (which agent is asking, how many turns it has had, what the tools returned) and calls
  the real tools, so everything it writes goes through the normal validation and approval paths.
  It is refused when ``ENVIRONMENT=production``.

Each turn is a real ``anthropic.types.Message`` plus the stream events the SDK would emit for it (raw
``content_block_delta`` events for thinking and text, and the SDK's high-level ``text`` events).
"""

from __future__ import annotations

import asyncio
import copy
import itertools
import json
import logging
import os
import re
from types import SimpleNamespace
from typing import Any

from anthropic.types import Message
from anthropic.types.beta import BetaMessage

log = logging.getLogger(__name__)

_ids = itertools.count(1)


def thinking(text: str) -> dict[str, Any]:
    return {"type": "thinking", "thinking": text, "signature": "sig-" + str(next(_ids))}


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value, "citations": None}


def tool_use(name: str, input: dict[str, Any], id: str | None = None) -> dict[str, Any]:
    return {"type": "tool_use", "id": id or f"toolu_{next(_ids):04d}", "name": name, "input": input}


def fallback(
    from_model: str = "claude-opus-5-5", to_model: str = "claude-opus-4-8", category: str | None = "cyber"
) -> dict[str, Any]:
    """A server-side fallback boundary block."""
    return {
        "type": "fallback",
        "from": {"model": from_model},
        "to": {"model": to_model},
        "trigger": {"type": "refusal", "category": category},
    }


def iteration(
    model: str, input_tokens: int, output_tokens: int, kind: str = "message", cache_read: int = 0
) -> dict[str, Any]:
    """One ``usage.iterations`` entry; kind is "message" (a declined attempt) or "fallback_message"."""
    return {
        "type": kind,
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_input_tokens": cache_read,
        "cache_creation_input_tokens": 0,
    }


def turn(
    *blocks: dict[str, Any],
    stop: str = "end_turn",
    usage: tuple[int, int, int, int] = (100, 20, 0, 0),
    stop_details: dict[str, Any] | None = None,
    model: str = "claude-opus-5-5",
    iterations: list[dict[str, Any]] | None = None,
) -> Message | BetaMessage:
    if stop == "tool_use" and not any(b["type"] == "tool_use" for b in blocks):
        raise ValueError("a tool_use turn needs a tool_use block")
    data = {
        "id": f"msg_{next(_ids):04d}",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": list(blocks),
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage[0],
            "output_tokens": usage[1],
            "cache_read_input_tokens": usage[2],
            "cache_creation_input_tokens": usage[3],
        },
    }
    if stop_details is not None:
        data["stop_details"] = stop_details
    if iterations is not None:
        data["usage"]["iterations"] = iterations
    if iterations is not None or any(b["type"] == "fallback" for b in blocks):
        return BetaMessage.model_validate(data)
    return Message.model_validate(data)


def _events(message: Message) -> list[Any]:
    events: list[Any] = []
    for block in message.content:
        if block.type == "thinking":
            for chunk in _chunks(block.thinking):
                delta = SimpleNamespace(type="thinking_delta", thinking=chunk)
                events.append(SimpleNamespace(type="content_block_delta", delta=delta))
                events.append(SimpleNamespace(type="thinking", thinking=chunk))
        elif block.type == "text":
            for chunk in _chunks(block.text):
                delta = SimpleNamespace(type="text_delta", text=chunk)
                events.append(SimpleNamespace(type="content_block_delta", delta=delta))
                events.append(SimpleNamespace(type="text", text=chunk))
        elif block.type == "tool_use":
            events.append(SimpleNamespace(type="content_block_start", content_block=block))
            events.append(SimpleNamespace(type="input_json", partial_json="{}"))
        elif block.type == "fallback":  # no deltas: an ordinary start/stop pair
            events.append(SimpleNamespace(type="content_block_start", content_block=block))
            events.append(SimpleNamespace(type="content_block_stop", content_block=block))
    events.append(SimpleNamespace(type="message_stop", message=message))
    return events


def _chunks(value: str, size: int = 12) -> list[str]:
    return [value[i : i + size] for i in range(0, len(value), size)] or [""]


class FakeStream:
    def __init__(self, item: Message | BaseException, delay: float = 0.0):
        self.item = item
        self.delay = delay

    async def __aenter__(self) -> FakeStream:
        if isinstance(self.item, BaseException):
            raise self.item
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for event in _events(self.item):  # type: ignore[arg-type]
            if self.delay:
                await asyncio.sleep(self.delay)
            yield event

    async def get_final_message(self) -> Message:
        return self.item  # type: ignore[return-value]


def _plain(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True, by_alias=True)  # wire names, e.g. "from"
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return copy.deepcopy(value)


class FakeMessages:
    def __init__(self, turns: list[Message | BaseException]):
        self.turns = list(turns)
        self.calls: list[dict[str, Any]] = []
        self.paths: list[str] = []

    def stream(self, **kwargs: Any) -> FakeStream:
        return self._next("messages", kwargs)

    def _next(self, path: str, kwargs: dict[str, Any]) -> FakeStream:
        self.calls.append(_plain(kwargs))
        self.paths.append(path)
        if not self.turns:
            raise AssertionError("FakeAnthropic ran out of scripted turns")
        return FakeStream(self.turns.pop(0))


class FakeBetaMessages:
    """``client.beta.messages``: accepts ``betas`` and ``fallbacks`` and shares the script."""

    def __init__(self, messages: FakeMessages):
        self._messages = messages

    def stream(self, **kwargs: Any) -> FakeStream:
        return self._messages._next("beta", kwargs)


class FakeAnthropic:
    def __init__(self, *turns: Message | BaseException):
        self.messages = FakeMessages(list(turns))
        self.beta = SimpleNamespace(messages=FakeBetaMessages(self.messages))

    @property
    def paths(self) -> list[str]:
        return self.messages.paths


# ---------------------------------------------------------------- LLM_FAKE=1 demo script


def _get(obj: Any, key: str, default: Any = None) -> Any:
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


class _Request:
    """What the scripted model reads from one ``messages.stream(**request)`` call."""

    def __init__(self, request: dict[str, Any]):
        self.tools = {t["name"] for t in request.get("tools") or []}
        self.messages: list[dict[str, Any]] = request.get("messages") or []
        # Assistant turns of THIS run carry content blocks; chat history turns are plain strings.
        self.turn = sum(
            1 for m in self.messages if m["role"] == "assistant" and not isinstance(m["content"], str)
        )
        prompt = next(
            (
                m["content"]
                for m in reversed(self.messages)
                if m["role"] == "user" and isinstance(m["content"], str)
            ),
            "",
        )
        self.task = re.split(r"</(?:project|review)_context>", prompt)[-1].strip()
        match = re.search(r"<project_context>\s*(\{.*?\})\s*</project_context>", prompt, re.S)
        try:
            self.context: dict[str, Any] = json.loads(match.group(1)) if match else {}
        except ValueError:
            self.context = {}

    @property
    def agent(self) -> str:
        for tool, agent in (
            ("delegate", "mentor"),
            ("finalize_review", "reviewer"),
            ("propose_plan", "planner"),
            ("propose_scope", "scope"),
            ("save_dataset_candidate", "datasets"),
        ):
            if tool in self.tools:
                return agent
        return "other"

    def results(self) -> dict[str, tuple[str, bool]]:
        """Tool name -> (content, is_error) for the tool results in the last user message."""
        if len(self.messages) < 2 or isinstance(self.messages[-1]["content"], str):
            return {}
        names = {
            _get(b, "id"): _get(b, "name")
            for b in self.messages[-2]["content"]
            if _get(b, "type") == "tool_use"
        }
        out: dict[str, tuple[str, bool]] = {}
        for block in self.messages[-1]["content"]:
            if _get(block, "type") == "tool_result":
                out[names.get(_get(block, "tool_use_id"), "?")] = (
                    str(_get(block, "content", "")),
                    bool(_get(block, "is_error", False)),
                )
        return out

    @property
    def title(self) -> str:
        return (self.context.get("project") or {}).get("title") or "your project"


def _json_result(req: _Request, tool: str) -> dict[str, Any]:
    content, is_error = req.results().get(tool, ("", True))
    if is_error:
        return {}
    try:
        value = json.loads(content.removesuffix("\n[truncated]"))
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _mentor(req: _Request) -> Message:
    task = req.task.lower()
    if req.turn == 0:
        if re.search(r"\b(plan|milestones?|schedule|timeline|gantt)\b", task):
            target = "planner"
            brief = f"Build and schedule a milestone plan for {req.title} that fits the deadline."
        elif re.search(r"\b(datasets?|papers?|prior work|related work)\b", task):
            target = "datasets"
            brief = f"Find and verify datasets and prior work for {req.title}."
        elif re.search(r"\b(hello|hi|thanks|thank you)\b", task) and len(task) < 40:
            return turn(
                text(
                    f"Hi! I am your project mentor for {req.title}. "
                    "Ask me to refine the scope, find datasets or plan milestones."
                )
            )
        else:
            target = "scope"
            brief = f"Refine the idea of {req.title} into a SMART scope with risks and a feasibility score."
        return turn(
            thinking(f"The team asked: {req.task[:200]!r}. This is a job for the {target} specialist."),
            text(f"I'll ask the {target} specialist to handle this."),
            tool_use("delegate", {"agent": target, "task": brief}),
            stop="tool_use",
            usage=(1200, 90, 0, 0),
        )
    content, is_error = req.results().get("delegate", ("", True))
    if is_error:
        return turn(text(f"The specialist could not finish: {content[:300]}"))
    return turn(
        text(
            "Done. The specialist's proposal is waiting for you below: accept it, edit it or reject it. "
            "Nothing changes in the project until you accept."
        ),
        usage=(1500, 60, 0, 0),
    )


def _scope(req: _Request) -> Message:
    if req.turn == 0:
        return turn(
            thinking("Read the project before proposing a scope."),
            tool_use("get_project_state", {}),
            stop="tool_use",
            usage=(900, 40, 0, 0),
        )
    if req.turn == 1:
        scope = {
            "title": f"Scope v1: {req.title}"[:120],
            "problem_statement": (
                f"{req.title} needs a narrow, testable goal that a small student team can deliver before the "
                "deadline. This scope fixes the problem, the data and the success measures up front."
            ),
            "objectives": [
                "Collect and clean one public dataset with a documented licence by week 3",
                "Train a baseline and one improved model, compared on a held-out test split",
                "Ship a working demo and a written report before the deadline",
            ],
            "in_scope": ["One public dataset", "A baseline and one improved model", "A web demo"],
            "out_of_scope": ["Collecting new labelled data", "Mobile apps", "Production deployment"],
            "deliverables": ["Source code repository", "Final report", "Demo video"],
            "success_metrics": ["Macro-F1 at least 10 points above the baseline", "Demo runs in under 2 s"],
            "risks": [
                {
                    "risk": "The dataset licence forbids redistribution",
                    "likelihood": "low",
                    "impact": "high",
                    "mitigation": "Shortlist two datasets and check licences in week 1",
                },
                {
                    "risk": "Training takes longer than planned",
                    "likelihood": "medium",
                    "impact": "medium",
                    "mitigation": "Start from a pretrained model and cap experiments",
                },
            ],
            "feasibility_score": 78,
            "feasibility_notes": "Feasible with public data and a pretrained model; risk is mostly schedule.",
        }
        return turn(
            text("Here is a tighter scope for the team to review."),
            tool_use("propose_scope", scope),
            stop="tool_use",
            usage=(2400, 700, 0, 0),
        )
    return turn(text("I proposed a refined scope (feasibility 78/100). Accept or edit it on the Scope page."))


def _planner(req: _Request) -> Message:
    if req.turn == 0:
        tasks = [
            {"key": "M1", "title": "Literature review and data", "effort_hours": 16, "depends_on": []},
            {"key": "M2", "title": "Baseline model", "effort_hours": 20, "depends_on": ["M1"]},
            {"key": "M3", "title": "Improved model", "effort_hours": 28, "depends_on": ["M2"]},
            {"key": "M4", "title": "Demo app", "effort_hours": 18, "depends_on": ["M1"]},
            {"key": "M5", "title": "Report and presentation", "effort_hours": 14, "depends_on": ["M3", "M4"]},
        ]
        return turn(
            thinking("Break the work down, then let the scheduler fit it to the deadline."),
            tool_use("schedule_milestones", {"tasks": tasks, "buffer_pct": 15}),
            stop="tool_use",
            usage=(1800, 300, 0, 0),
        )
    if req.turn == 1:
        schedule = _json_result(req, "schedule_milestones")
        keys = [t["key"] for t in schedule.get("tasks", [])] or ["M1", "M2", "M3", "M4", "M5"]
        details = [
            {
                "key": key,
                "description": f"Complete milestone {key} and record the results in the repository.",
                "deliverables": [f"{key} summary in the README"],
                "checklist_item_ids": [],
            }
            for key in keys
        ]
        return turn(
            text("The schedule is ready; proposing it as the plan."),
            tool_use(
                "propose_plan",
                {
                    "title": f"Plan v1: {len(keys)} milestones",
                    "summary": (
                        "Data first, then a baseline and an improved model in sequence while the demo is "
                        "built in parallel. The model work is the critical path."
                    ),
                    "milestones": details,
                },
            ),
            stop="tool_use",
            usage=(2600, 500, 0, 0),
        )
    return turn(text("I proposed a 5-milestone plan. Accept it on the Plan page to see the Gantt chart."))


def _datasets(req: _Request) -> Message:
    if req.turn == 0:
        return turn(
            thinking("Save one well-known dataset and one paper."),
            tool_use(
                "save_dataset_candidate",
                {
                    "source": "huggingface",
                    "name": "stanfordnlp/imdb",
                    "url": "https://huggingface.co/datasets/stanfordnlp/imdb",
                    "license": "other",
                    "size": "50K reviews, 84 MB",
                    "modality": "text",
                    "description": "Movie reviews labelled positive or negative.",
                    "fit_score": 72,
                    "rationale": "Clean binary labels; a good baseline dataset.",
                },
            ),
            tool_use(
                "save_paper",
                {
                    "title": "Attention Is All You Need",
                    "url": "https://arxiv.org/abs/1706.03762",
                    "year": 2017,
                    "venue": "NeurIPS",
                    "authors": "Vaswani et al.",
                    "summary": "Introduces the Transformer. It replaces recurrence with attention.",
                    "relevance": "The architecture behind the pretrained models the team will fine-tune.",
                },
            ),
            stop="tool_use",
            usage=(1500, 400, 0, 0),
        )
    saved = [name for name, (_, err) in req.results().items() if not err]
    return turn(text(f"Saved {len(saved)} item(s) to the Datasets page. Shortlist the ones you want to use."))


def _earlier_json(req: _Request, tool: str) -> dict[str, Any]:
    """The JSON result of the first call to ``tool`` anywhere in this run (not only the last turn)."""
    ids = {
        _get(b, "id")
        for m in req.messages
        if m["role"] == "assistant" and not isinstance(m["content"], str)
        for b in m["content"]
        if _get(b, "type") == "tool_use" and _get(b, "name") == tool
    }
    for m in req.messages:
        if m["role"] != "user" or isinstance(m["content"], str):
            continue
        for block in m["content"]:
            if _get(block, "type") == "tool_result" and _get(block, "tool_use_id") in ids:
                if _get(block, "is_error", False):
                    return {}
                try:
                    value = json.loads(str(_get(block, "content", "")).removesuffix("\n[truncated]"))
                except ValueError:
                    return {}
                return value if isinstance(value, dict) else {}
    return {}


def _last_results_in_order(req: _Request, tool: str) -> list[dict[str, Any]]:
    """Every result of ``tool`` in the last turn, in the order the calls were made."""
    if len(req.messages) < 2 or isinstance(req.messages[-1]["content"], str):
        return []
    order = [_get(b, "id") for b in req.messages[-2]["content"] if _get(b, "name") == tool]
    found = {
        _get(b, "tool_use_id"): b
        for b in req.messages[-1]["content"]
        if _get(b, "type") == "tool_result" and not _get(b, "is_error", False)
    }
    out = []
    for tool_id in order:
        try:
            out.append(json.loads(str(_get(found[tool_id], "content", ""))) if tool_id in found else {})
        except ValueError:
            out.append({})
    return out


def _reviewer(req: _Request) -> Message:
    if req.turn == 0:
        return turn(
            thinking("Read the rubric and the submission first."),
            tool_use("get_checklist", {}),
            tool_use("read_submission", {}),
            stop="tool_use",
            usage=(2000, 80, 0, 0),
        )
    results = req.results()
    if "finalize_review" in results:
        return turn(text("Review complete. Open the report for item-by-item feedback."))
    if "assess_item" in results:
        return turn(
            tool_use(
                "finalize_review",
                {
                    "summary": "The submission shows a clear direction and early progress. Several rubric "
                    "items still need evidence before the next milestone.",
                    "verdict": "Needs work",
                    "strengths": ["Clear problem framing", "Steady progress"],
                    "next_actions": ["Add evaluation results", "Link the dataset licence", "Write tests"],
                    "schedule_status": "on_track",
                },
            ),
            stop="tool_use",
            usage=(5200, 300, 0, 0),
        )
    checklist = _earlier_json(req, "get_checklist")
    submission = _earlier_json(req, "read_submission")
    items = checklist.get("items", [])
    body = (submission.get("text") or "").strip()
    applicable = [i for i in items if i.get("applicable", True)]
    if body and applicable and "find_evidence" in req.tools and "find_evidence" not in results:
        # One semantic evidence search per applicable checklist item, as the reviewer prompt asks.
        searches = [
            tool_use("find_evidence", {"query": f"{i.get('title', i['id'])}. {i.get('evidence', '')}"[:300]})
            for i in applicable
        ]
        return turn(
            text("Searching the submission for evidence for each checklist item."),
            *searches,
            stop="tool_use",
            usage=(3000, 200, 0, 0),
        )
    evidence = _last_results_in_order(req, "find_evidence")
    fallback_quote = re.sub(r"\s+", " ", re.sub(r"\[page \d+\]", " ", body)).strip()[:80].strip()
    calls = []
    applicable_index = 0
    for i, item in enumerate(items):
        if not item.get("applicable", True):
            status, score, quote = "na", 0, ""
        else:
            hits = (evidence[applicable_index] if applicable_index < len(evidence) else {}).get(
                "results"
            ) or []
            applicable_index += 1
            quote = (hits[0]["text"][:80].strip() if hits else "") or fallback_quote
            if quote and i % 3 != 2:
                status, score = ("met", 1) if i % 3 == 0 else ("partial", 0.5)
            else:
                status, score, quote = "missing", 0, ""
        calls.append(
            tool_use(
                "assess_item",
                {
                    "item_id": item["id"],
                    "status": status,
                    "score": score,
                    "evidence": quote,
                    "feedback": f"{item.get('title', item['id'])}: add concrete evidence next time.",
                },
            )
        )
    if not calls:
        return turn(text("The checklist could not be read, so no review was recorded."))
    return turn(text("Assessing every checklist item."), *calls, stop="tool_use", usage=(5000, 900, 0, 0))


SCRIPTS = {
    "mentor": _mentor,
    "scope": _scope,
    "planner": _planner,
    "datasets": _datasets,
    "reviewer": _reviewer,
}


def script_turn(request: dict[str, Any]) -> Message:
    req = _Request(request)
    handler = SCRIPTS.get(req.agent)
    if handler is None:
        return turn(text(f"(fake model) Noted: {req.task[:200]}"))
    return handler(req)


class _DemoMessages:
    def __init__(self, delay: float):
        self.delay = delay

    def stream(self, **request: Any) -> FakeStream:
        request.pop("betas", None)
        request.pop("fallbacks", None)
        return FakeStream(script_turn(request), delay=self.delay)


class DemoScriptClient:
    """``client.messages.stream`` / ``client.beta.messages.stream`` answering from the demo scenario."""

    scripted = True  # no model is called: runs record $0 and 0 tokens (llm.is_scripted)

    def __init__(self, delay: float = 0.02):
        self.messages = _DemoMessages(delay)
        self.beta = SimpleNamespace(messages=self.messages)


def fake_enabled() -> bool:
    return os.environ.get("LLM_FAKE", "").strip().lower() in ("1", "true", "yes", "on")


def install_from_env(is_production: bool) -> bool:
    """Install the scripted client when LLM_FAKE is set (never in production). Returns whether it is on."""
    from app.agents import llm

    if not fake_enabled():
        return False
    if is_production:
        log.error("LLM_FAKE is ignored when ENVIRONMENT=production; the real model client is used")
        return False
    delay = float(os.environ.get("LLM_FAKE_DELAY_MS", "20")) / 1000
    client = DemoScriptClient(delay=delay)
    llm.set_client_factory(lambda: client)
    log.warning("LLM_FAKE is on: agent runs use a scripted fake model, not Claude (test/demo only)")
    return True


__all__ = [
    "DemoScriptClient",
    "fallback",
    "iteration",
    "FakeAnthropic",
    "FakeBetaMessages",
    "FakeMessages",
    "FakeStream",
    "install_from_env",
    "script_turn",
    "text",
    "thinking",
    "tool_use",
    "turn",
]
