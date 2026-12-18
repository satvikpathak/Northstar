"""Agent runtime: one manual tool-use loop over the Messages API, traced to the database and streamed as SSE.

``AgentRuntime.run`` is an async generator of event dicts ``{"type": ..., "data": {...}}`` following the SSE
contract in docs/ARCHITECTURE.md. Every event's data also carries ``agent`` and ``run_id`` so a client can
tell a delegated specialist's events from the mentor's in the same stream.

Persistence: one ``agent_run`` row per run (tokens, cost, status, final text) and ``agent_step`` rows for
thinking, text, tool calls/results, delegations, proposals and errors.

Called by: app.api.agents_routes (chat, runs, stream) and app.main (closing interrupted runs).
Calls: app.agents.llm (Claude client), app.agents.tools.registry (tools), app.agents.pricing,
    app.services.spend_ledger, app.config (agent_* settings).
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from datetime import timedelta
from typing import Any

from sqlalchemy import update
from sqlmodel import Session, col, select

from app.agents import llm
from app.agents.pricing import TokenUsage, call_usage
from app.agents.seed import ensure_agent_configs
from app.agents.tools.project import project_state, resolve_checklist
from app.agents.tools.registry import ToolContext, ToolError, get_tool, tool_definitions, validate_input
from app.config import get_settings
from app.db import engine
from app.models import AgentConfig, AgentRun, AgentStep, Project, Review, Submission, utcnow
from app.services import spend_ledger

log = logging.getLogger(__name__)

# Tunables (delegation depth, history length, tool-result sizes, thinking display) live in app/config.py
# (agent_* fields); per-agent prompt, model, effort, tools and max steps live in the AgentConfig row.
# Blocks from a model that declined mid-output: not echoed back when they come before the final fallback
# block (the docs' "Continuing the conversation" rules); the fallback block itself stays where it was.
DROPPED_BEFORE_FALLBACK = frozenset({"thinking", "redacted_thinking", "connector_text", "tool_use"})

Event = dict[str, Any]

INTERRUPTED_MESSAGE = "Interrupted by a server restart"


# Runs and reviews this process is streaming right now. A periodic sweep closes rows left "running" by a
# crash once they pass the grace; these are still alive here, so it skips them however old they are.
LIVE_RUNS: set[int] = set()
LIVE_REVIEWS: set[int] = set()


def fail_interrupted_runs(
    session: Session,
    grace_s: int = 0,
    live_runs: frozenset[int] = frozenset(),
    live_reviews: frozenset[int] = frozenset(),
) -> tuple[int, int]:
    """Close runs and reviews still marked ``running`` from before this process started.

    Runs execute inside the API process (SSE), so after a restart nothing can still be working on them.
    During a zero-downtime deploy the old instance may still be streaming a recent run: only rows
    older than ``grace_s`` are closed. A run lives inside its request, so a grace above the longest run is
    safe (INTERRUPTED_RUN_GRACE_S).
    Returns (runs, reviews) closed.
    """
    now = utcnow()
    cutoff = now - timedelta(seconds=grace_s)
    runs = session.exec(
        update(AgentRun)
        .where(
            col(AgentRun.status) == "running",
            col(AgentRun.started_at) <= cutoff,
            col(AgentRun.id).not_in(live_runs),
        )
        .values(status="failed", error=INTERRUPTED_MESSAGE, finished_at=now)
    ).rowcount
    reviews = session.exec(
        update(Review)
        .where(
            col(Review.status) == "running",
            col(Review.created_at) <= cutoff,
            col(Review.id).not_in(live_reviews),
        )
        .values(status="failed")
    ).rowcount
    session.commit()
    if runs or reviews:
        log.warning("Marked %s interrupted run(s) and %s review(s) as failed", runs, reviews)
    return runs or 0, reviews or 0


def sweep_interrupted(grace_s: int) -> tuple[int, int]:
    """Close runs/reviews a crashed instance left running (older than the grace, not streaming here).

    The restart after a crash skips rows younger than the grace (they might belong to the other instance of a
    zero-downtime deploy), so without this sweep they would stay "running" and the UI would poll them forever.
    """
    with Session(engine) as session:
        return fail_interrupted_runs(session, grace_s, frozenset(LIVE_RUNS), frozenset(LIVE_REVIEWS))


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _trace_output(output: Any) -> Any:
    text = _json(output)
    limit = get_settings().agent_trace_output_chars
    if len(text) <= limit:
        return output
    return {"truncated": True, "preview": text[:limit]}


def _fallback_boundary(content: list[Any]) -> int:
    """Index of the last ``fallback`` block in a response, or -1."""
    for i in range(len(content) - 1, -1, -1):
        if getattr(content[i], "type", None) == "fallback":
            return i
    return -1


def echo_content(content: list[Any]) -> list[Any]:
    """The assistant content to send back next turn: unchanged, minus a declined model's internal blocks."""
    boundary = _fallback_boundary(content)
    if boundary < 0:
        return list(content)
    return [
        block
        for i, block in enumerate(content)
        if i >= boundary or getattr(block, "type", None) not in DROPPED_BEFORE_FALLBACK
    ]


def fallback_records(requested_model: str, response: Any) -> list[dict[str, Any]]:
    """One trace record per model hand-over in this response (none when the requested model served it)."""
    records = []
    for block in response.content:
        if getattr(block, "type", None) != "fallback":
            continue
        source = getattr(block, "from_", None)
        target = getattr(block, "to", None)
        trigger = getattr(block, "trigger", None)
        records.append(
            {
                "from_model": getattr(source, "model", None),
                "to_model": getattr(target, "model", None),
                "category": getattr(trigger, "category", None),
                "sticky": False,
            }
        )
    iterations = getattr(getattr(response, "usage", None), "iterations", None) or []
    served_by_fallback = any(getattr(entry, "type", None) == "fallback_message" for entry in iterations)
    if not records and served_by_fallback:
        # Sticky routing: an earlier turn fell back, so the API sent this one straight to the fallback model.
        records.append(
            {
                "from_model": requested_model,
                "to_model": getattr(response, "model", None),
                "category": None,
                "sticky": True,
            }
        )
    return records


def normalise_history(history: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Turn stored chat rows into alternating user/assistant text turns that start with a user turn."""
    turns: list[dict[str, Any]] = []
    for item in history[-get_settings().agent_history_turns :]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role not in ("user", "assistant") or not content:
            continue
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n\n" + content
        else:
            turns.append({"role": role, "content": content})
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    return turns


class AgentRuntime:
    def __init__(
        self,
        session_factory: Callable[[], Session] | None = None,
        client_factory: Callable[[], Any] | None = None,
    ):
        self._session_factory = session_factory or (lambda: Session(engine))
        # None: each run uses its user's own key (llm.client_for_user). Tests pass a factory.
        self._client_factory = client_factory

    # ------------------------------------------------------------------ public entry point

    async def run(
        self,
        agent_key: str,
        *,
        project_id: int | None,
        task: str,
        trigger: str = "api",
        history: list[dict[str, str]] | None = None,
        extra: dict[str, Any] | None = None,
        parent_run_id: int | None = None,
        depth: int = 0,
        ancestry: tuple[str, ...] = (),
        session: Session | None = None,
        user_id: int | None = None,
    ) -> AsyncIterator[Event]:
        """Run one agent to completion, yielding SSE events. Never raises for model or tool failures."""
        own_session = session is None
        db = session or self._session_factory()
        inner = self._run(
            db,
            agent_key,
            project_id,
            task,
            trigger,
            history or [],
            extra or {},
            parent_run_id,
            depth,
            ancestry,
            user_id,
        )
        try:
            async for event in inner:
                yield event
        finally:
            await inner.aclose()  # an interrupted run records that it was cancelled
            if own_session:
                db.close()

    # ------------------------------------------------------------------ the loop

    async def _run(
        self,
        db: Session,
        agent_key: str,
        project_id: int | None,
        task: str,
        trigger: str,
        history: list[dict[str, str]],
        extra: dict[str, Any],
        parent_run_id: int | None,
        depth: int,
        ancestry: tuple[str, ...],
        user_id: int | None = None,
    ) -> AsyncIterator[Event]:
        cfg = db.get(AgentConfig, agent_key)
        if cfg is None:
            ensure_agent_configs(db)
            cfg = db.get(AgentConfig, agent_key)
        project = db.get(Project, project_id) if project_id is not None else None
        client: Any = None
        client_error: Exception | None = None
        if cfg is not None:
            try:
                client = self._client_factory() if self._client_factory else llm.client_for_user(db, user_id)
            except llm.LLMNotConfiguredError as exc:
                client_error = exc
        # The user's chosen model (OpenAI, Gemini or a Claude model) replaces the agent's own model.
        model = (getattr(client, "model_override", None) or cfg.model) if cfg else ""

        run = AgentRun(
            project_id=project_id,
            agent=agent_key,
            parent_run_id=parent_run_id,
            user_id=user_id,
            trigger=trigger,
            model=model,
            task=task,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        assert run.id is not None
        state = _RunState(db=db, run=run, agent=agent_key)
        LIVE_RUNS.add(run.id)

        loop = None
        try:
            yield state.event(
                "run_started",
                {"run_id": run.id, "agent": agent_key, "model": run.model, "parent_run_id": parent_run_id},
            )
            if cfg is None:
                raise _RunFailed(f"Unknown agent '{agent_key}'.")
            if not cfg.enabled:
                raise _RunFailed(f"The {cfg.name} agent is disabled on the Admin page.")
            if project_id is not None and project is None:
                raise _RunFailed(f"Project {project_id} does not exist.")
            if client_error is not None:
                raise client_error
            ctx = ToolContext(
                session=db, project=project, run_id=run.id, agent=agent_key, depth=depth, extra=extra
            )
            loop = self._loop(state, cfg, model, client, ctx, task, history, ancestry)
            async for event in loop:
                yield event
        except _RunFailed as exc:
            state.fail(str(exc))
            yield state.error_event(str(exc))
        except llm.LLMNotConfiguredError as exc:
            state.fail(str(exc))
            yield state.error_event(str(exc))
        except llm.API_ERRORS as exc:
            message = llm.describe_api_error(exc)
            log.warning("Agent run %s failed on the model API: %s", run.id, message)
            state.fail(message)
            yield state.error_event(message)
        except Exception as exc:  # never crash the SSE stream
            log.exception("Agent run %s crashed", run.id)
            message = f"Internal error in the agent runtime ({type(exc).__name__})."
            state.recover()  # a database error leaves the session needing a rollback
            state.fail(message)
            yield state.error_event(message)
        except BaseException:
            # Client disconnected / task cancelled: record it, then let cancellation propagate.
            state.recover()
            state.finish("failed", error="Cancelled: the client disconnected before the run finished.")
            raise
        finally:
            LIVE_RUNS.discard(run.id)
            if loop is not None:
                await loop.aclose()

        yield state.event(
            "run_finished",
            {"run_id": run.id, "status": run.status, "final_text": run.final_text, "error": run.error},
        )

    async def _loop(
        self,
        state: _RunState,
        cfg: AgentConfig,
        model: str,
        client: Any,
        ctx: ToolContext,
        task: str,
        history: list[dict[str, str]],
        ancestry: tuple[str, ...],
    ) -> AsyncIterator[Event]:
        allowed = [t for t in cfg.tools if get_tool(t) is not None]
        unknown = sorted(set(cfg.tools) - set(allowed))
        if unknown:
            log.warning("Agent %s lists unknown tools %s; ignoring them", cfg.key, unknown)
        # A specialist already at the deepest level may not delegate further.
        if ctx.depth >= get_settings().agent_max_delegation_depth and "delegate" in allowed:
            allowed.remove("delegate")
        tools = tool_definitions(allowed)
        # One cache breakpoint on the system prompt caches the tools + system prefix (tools render first).
        # Measured 2026-12-16 on the seeded agents, estimated as characters / 4 (not a tokenizer count):
        # mentor ~860, scope ~1,320, planner ~1,380, reviewer ~1,480, datasets ~1,930 tokens. The minimum
        # cacheable prefix is 512 tokens on Opus 5.5, Sonnet 5.5 and Haiku 5.5, so every seeded prefix
        # caches; the 4,096 minimum applies only to Opus 4.6/4.5 and Haiku 4.5. A turn served by the Opus
        # 4.8 fallback (minimum 1,024) does not cache the mentor's prefix. Prompts are not padded to reach
        # a minimum; check usage.cache_read_input_tokens if a prompt is shortened on the Admin page.
        system = [{"type": "text", "text": cfg.system_prompt, "cache_control": {"type": "ephemeral"}}]
        messages = self._initial_messages(ctx, task, history)
        all_text: list[str] = []
        scripted = llm.is_scripted(client)

        for turn in range(cfg.max_steps):
            request: dict[str, Any] = {
                "model": model,
                "max_tokens": get_settings().agent_max_tokens,
                "system": system,
                "messages": messages,
                "thinking": {"type": "adaptive", "display": get_settings().agent_thinking_display},
                "output_config": {"effort": cfg.effort},
                # Automatic caching: a second breakpoint that follows the end of the conversation, so each
                # turn of the tool loop reads the previous turns (tool results included) from the cache.
                # Measured on the first real run: without it only the system prompt was cached and the
                # scope agent's third turn paid full price for ~24k input tokens of its own history.
                "cache_control": {"type": "ephemeral"},
            }
            if tools:
                request["tools"] = tools
            thinking_parts: list[str] = []
            text_parts: list[str] = []
            # Every model call reserves its worst-case cost first (daily caps, checked under a lock so
            # concurrent runs cannot overshoot together) and settles to its real cost afterwards. A call that
            # never reports usage (client disconnect, cancel, failure mid-stream) keeps the reservation.
            bind = ctx.session.get_bind()
            entry_id, problem = spend_ledger.reserve(
                bind,
                model=model,
                amount=0.0 if scripted else await spend_ledger.reservation(client, model, request),
                project_id=ctx.project.id if ctx.project is not None else None,
                user_id=state.run.user_id,
                run_id=state.run.id,
                include_global=not getattr(client, "own_key", False),
            )
            if problem is not None:
                raise _RunFailed(problem.message)
            charge: float | None = None
            accepted = False
            try:
                started = time.monotonic()
                async with llm.message_stream(client, request) as stream:
                    accepted = True  # the API took the call; from here on it may be billed
                    async for event in stream:
                        if event.type == "text":
                            text_parts.append(event.text)
                            yield state.event("text", {"delta": event.text})
                        elif (
                            event.type == "content_block_delta"
                            and getattr(event.delta, "type", "") == "thinking_delta"
                        ):
                            thinking_parts.append(event.delta.thinking)
                            yield state.event("thinking", {"text": event.delta.thinking})
                    response = await stream.get_final_message()
                latency = int((time.monotonic() - started) * 1000)
                # The LLM_FAKE script's token counts are made up: nothing is billed, so nothing is recorded.
                charge = state.add_usage(None if scripted else response.usage)
            except llm.API_ERRORS as exc:
                if not accepted and llm.rejected_unprocessed(exc):
                    charge = 0.0  # refused outright (a 4xx) when the stream was opened: nothing is billed
                raise
            finally:
                assert entry_id is not None
                spend_ledger.settle(bind, entry_id, charge)
            if thinking_parts:
                state.step("thinking", {"text": "".join(thinking_parts)}, latency_ms=latency)
            turn_text = "".join(text_parts) or "".join(b.text for b in response.content if b.type == "text")
            if turn_text:
                all_text.append(turn_text)
                state.step("text", {"text": turn_text, "turn": turn}, latency_ms=latency)
            yield state.usage_event()
            for record in fallback_records(model, response):
                state.step("fallback", record)
                yield state.event("fallback", record)

            # Keep the assistant turn as returned (thinking and fallback blocks included); after a mid-output
            # fallback, the declining model's thinking and tool calls are dropped and never run.
            content = list(response.content)
            messages.append({"role": "assistant", "content": echo_content(content)})
            tool_uses = [b for b in content[_fallback_boundary(content) + 1 :] if b.type == "tool_use"]
            stop = response.stop_reason
            last_turn = turn + 1 >= cfg.max_steps

            if stop == "tool_use" and tool_uses:
                if last_turn:
                    state.finish(
                        "step_limit", final_text=turn_text, error=f"Stopped after {cfg.max_steps} steps."
                    )
                    return
                results: list[dict[str, Any]] = []
                for block in tool_uses:
                    tool_events = self._execute_tool(state, cfg, ctx, block, results, allowed, ancestry)
                    async with aclosing(tool_events):  # a cancelled run also closes a running child run
                        async for event in tool_events:
                            yield event
                # All results in ONE user message: the API requires every tool_result of a turn to come back
                # together in the next user message.
                messages.append({"role": "user", "content": results})
                continue
            if stop == "pause_turn":
                if last_turn:
                    state.finish(
                        "step_limit", final_text=turn_text, error=f"Stopped after {cfg.max_steps} steps."
                    )
                    return
                continue
            if stop == "refusal":
                details = getattr(response, "stop_details", None)
                category = getattr(details, "category", None) if details is not None else None
                explanation = getattr(details, "explanation", None) if details is not None else None
                reason = "The model declined this request" + (f" ({category})" if category else "")
                if explanation:
                    reason += f": {explanation}"
                state.step("error", {"message": reason, "stop_reason": "refusal"})
                state.finish("refused", final_text=turn_text, error=reason)
                return
            if stop == "max_tokens":
                if tool_uses:
                    message = (
                        "The response hit the max_tokens limit while a tool call was being written; "
                        "the incomplete tool call was not run."
                    )
                    state.step("error", {"message": message, "stop_reason": "max_tokens"})
                    yield state.error_event(message, persist=False)
                    state.finish("failed", final_text=turn_text, error=message)
                    return
                message = "The answer was cut off at the max_tokens limit."
                yield state.error_event(message)
                state.finish("done", final_text=turn_text or "\n\n".join(all_text), error=message)
                return
            if stop in ("end_turn", "stop_sequence"):
                state.finish("done", final_text=turn_text or (all_text[-1] if all_text else ""))
                return
            message = f"The model stopped unexpectedly (stop_reason={stop})."
            yield state.error_event(message)
            state.finish("failed", final_text=turn_text, error=message)
            return

        state.finish("step_limit", error=f"Stopped after {cfg.max_steps} steps.")  # pragma: no cover

    # ------------------------------------------------------------------ context

    def _initial_messages(
        self, ctx: ToolContext, task: str, history: list[dict[str, str]]
    ) -> list[dict[str, Any]]:
        blocks: list[str] = []
        if ctx.project is not None:
            state = project_state(ctx.session, ctx.project)
            blocks.append(f"<project_context>\n{_json(state)}\n</project_context>")
        if ctx.extra.get("review_id"):
            blocks.append(f"<review_context>\n{_json(self._review_context(ctx))}\n</review_context>")
        blocks.append(task.strip())
        content = "\n\n".join(blocks)
        messages = normalise_history(history)
        if messages and messages[-1]["role"] == "user":
            messages[-1] = {"role": "user", "content": messages[-1]["content"] + "\n\n" + content}
        else:
            messages.append({"role": "user", "content": content})
        return messages

    @staticmethod
    def _review_context(ctx: ToolContext) -> dict[str, Any]:
        review = ctx.session.get(Review, ctx.extra["review_id"])
        submission = (
            ctx.session.get(Submission, ctx.extra.get("submission_id"))
            if ctx.extra.get("submission_id")
            else None
        )
        checklist = resolve_checklist(ctx.session, ctx.project, ctx.extra.get("checklist_id"))
        return {
            "review_id": review.id if review else None,
            "submission": None
            if submission is None
            else {
                "id": submission.id,
                "kind": submission.kind,
                "title": submission.title,
                "stage": submission.stage,
            },
            "checklist": None if checklist is None else {"id": checklist.id, "name": checklist.name},
        }

    # ------------------------------------------------------------------ tools

    async def _execute_tool(
        self,
        state: _RunState,
        cfg: AgentConfig,
        ctx: ToolContext,
        block: Any,
        results: list[dict[str, Any]],
        allowed: list[str],
        ancestry: tuple[str, ...],
    ) -> AsyncIterator[Event]:
        name = block.name
        args = block.input if isinstance(block.input, dict) else {}
        call_step = state.step("tool_call", {"input": args, "tool_use_id": block.id}, tool=name)
        yield state.event("tool_call", {"step_id": call_step.id, "tool": name, "input": args})

        started = time.monotonic()
        output: Any = None
        summary = ""
        error: str | None = None
        spec = get_tool(name)
        if spec is None or name not in allowed:
            error = f"Tool '{name}' is not available to the {cfg.name} agent."
        elif not isinstance(block.input, dict):
            error = "Tool input must be a JSON object."
        elif problems := validate_input(spec.input_schema, args):
            error = "Invalid input: " + "; ".join(problems[:8])
        elif name == "delegate":
            holder: dict[str, Any] = {}
            delegate_events = self._delegate(state, ctx, args, ancestry, holder)
            async with aclosing(delegate_events):
                async for event in delegate_events:
                    yield event
            output, summary, error = holder.get("output"), holder.get("summary", ""), holder.get("error")
        else:
            ctx.events.clear()
            try:
                result = await spec.handler(ctx, args)
                output, summary = result.output, result.summary
            except ToolError as exc:
                ctx.session.rollback()  # never commit half of what a failed tool added
                error = str(exc)
            except Exception as exc:
                log.exception("Tool %s crashed in run %s", name, state.run.id)
                ctx.session.rollback()
                error = f"The tool failed unexpectedly ({type(exc).__name__})."
            for queued in ctx.events:
                state.step(queued["type"], queued["data"])
                yield state.event(queued["type"], queued["data"])
            ctx.events.clear()

        latency = int((time.monotonic() - started) * 1000)
        ok = error is None
        if ok:
            content = _json(output)
            limit = get_settings().agent_tool_result_chars
            if len(content) > limit:
                content = content[:limit] + "\n[truncated]"
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": content})
        else:
            summary = summary or error or "error"
            results.append(
                {"type": "tool_result", "tool_use_id": block.id, "content": error, "is_error": True}
            )
        trace_output = _trace_output(output) if ok else {"error": error}
        state.step(
            "tool_result",
            {"call_step_id": call_step.id, "ok": ok, "summary": summary, "output": trace_output},
            tool=name,
            latency_ms=latency,
        )
        yield state.event(
            "tool_result",
            {"step_id": call_step.id, "tool": name, "ok": ok, "summary": summary, "output": trace_output},
        )

    async def _delegate(
        self,
        state: _RunState,
        ctx: ToolContext,
        args: dict[str, Any],
        ancestry: tuple[str, ...],
        holder: dict[str, Any],
    ) -> AsyncIterator[Event]:
        target = args["agent"]
        task = args["task"].strip()
        chain = (*ancestry, state.agent)
        max_depth = get_settings().agent_max_delegation_depth
        if ctx.depth + 1 > max_depth:
            holder["error"] = f"Delegation depth limit ({max_depth}) reached; answer directly instead."
            return
        if target in chain:
            holder["error"] = f"Delegation loop refused: {' -> '.join((*chain, target))}."
            return
        if not task:
            holder["error"] = "task must describe what the specialist should do."
            return
        extra: dict[str, Any] = {}
        if target == "reviewer":
            try:
                extra = self._prepare_review(ctx)
            except ToolError as exc:
                holder["error"] = str(exc)
                return

        child_id: int | None = None
        final: dict[str, Any] = {}
        child = self.run(
            target,
            project_id=ctx.project.id if ctx.project else None,
            task=task,
            trigger="delegate",
            extra=extra,
            parent_run_id=state.run.id,
            depth=ctx.depth + 1,
            ancestry=chain,
            session=ctx.session,
            user_id=state.run.user_id,
        )
        try:
            async with aclosing(child):
                async for event in child:
                    data = event["data"]
                    if event["type"] == "run_started" and child_id is None:
                        child_id = data["run_id"]
                        if extra.get("review_id"):
                            review = ctx.session.get(Review, extra["review_id"])
                            if review is not None:
                                review.run_id = child_id
                                ctx.session.add(review)
                                ctx.session.commit()
                        delegate_data = {"to_agent": target, "task": task, "child_run_id": child_id}
                        state.step("delegate", delegate_data)
                        yield state.event("delegate", delegate_data)
                    if event["type"] == "run_finished" and data.get("run_id") == child_id:
                        final = data
                    yield event
        finally:
            if extra.get("review_id"):
                review = ctx.session.get(Review, extra["review_id"])
                if review is not None and review.status == "running":
                    review.status = "failed"
                    ctx.session.add(review)
                    ctx.session.commit()
        status = final.get("status", "failed")
        text = final.get("final_text", "")
        output = {"agent": target, "child_run_id": child_id, "status": status, "final_text": text}
        holder["output"] = output
        holder["summary"] = f"{target} finished: {status}"
        if status != "done":
            child = ctx.session.get(AgentRun, child_id) if child_id else None
            reason = child.error if child and child.error else status
            holder["error"] = (
                f"The {target} agent did not finish ({status}): {reason}. Partial answer: {text[:2000]}"
            )

    @staticmethod
    def _prepare_review(ctx: ToolContext) -> dict[str, Any]:
        project = ctx.require_project()
        submission = ctx.session.exec(
            select(Submission).where(Submission.project_id == project.id).order_by(col(Submission.id).desc())
        ).first()
        if submission is None:
            raise ToolError("There is no submission to review yet; ask the team to upload one first.")
        checklist = resolve_checklist(ctx.session, project)
        if checklist is None:
            raise ToolError("No checklist is configured, so a review cannot run.")
        review = Review(project_id=project.id, submission_id=submission.id, checklist_id=checklist.id)
        ctx.session.add(review)
        ctx.session.commit()
        ctx.session.refresh(review)
        return {"review_id": review.id, "submission_id": submission.id, "checklist_id": checklist.id}


class _RunFailed(Exception):
    pass


class _RunState:
    """Bookkeeping for one run: step rows, usage totals and the final status."""

    def __init__(self, db: Session, run: AgentRun, agent: str):
        self.db = db
        self.run = run
        self.agent = agent
        self.usage = TokenUsage()
        self.cost = 0.0
        self.idx = 0

    def event(self, event_type: str, data: dict[str, Any]) -> Event:
        return {"type": event_type, "data": {**data, "agent": self.agent, "run_id": self.run.id}}

    def error_event(self, message: str, persist: bool = True) -> Event:
        if persist:
            self.step("error", {"message": message})
        return self.event("error", {"message": message})

    def usage_event(self) -> Event:
        return self.event(
            "usage",
            {
                "input_tokens": self.run.input_tokens,
                "output_tokens": self.run.output_tokens,
                "cache_read_tokens": self.run.cache_read_tokens,
                "cache_write_tokens": self.run.cache_write_tokens,
                "cost_usd": self.run.cost_usd,
            },
        )

    def step(
        self, step_type: str, payload: dict[str, Any], tool: str | None = None, latency_ms: int | None = None
    ):
        row = AgentStep(
            run_id=self.run.id,
            idx=self.idx,
            type=step_type,
            tool=tool,
            payload=payload,
            latency_ms=latency_ms,
        )
        self.idx += 1
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def add_usage(self, usage: Any) -> float:
        """Add one model call's usage to the run; returns that call's cost in USD (unrounded)."""
        tokens, cost = call_usage(self.run.model, usage)
        self.usage.add(tokens)
        self.cost += cost
        self.run.input_tokens = self.usage.input_tokens
        self.run.output_tokens = self.usage.output_tokens
        self.run.cache_read_tokens = self.usage.cache_read_input_tokens
        self.run.cache_write_tokens = self.usage.cache_creation_input_tokens
        self.run.cost_usd = round(self.cost, 6)
        self.db.add(self.run)
        self.db.commit()
        return cost

    def finish(self, status: str, final_text: str = "", error: str | None = None) -> None:
        if self.run.status != "running":
            return
        self.run.status = status
        self.run.final_text = final_text
        self.run.error = error
        self.run.finished_at = utcnow()
        try:
            self.db.add(self.run)
            self.db.commit()
        except Exception:  # recording the outcome must never break the stream
            log.exception("Could not record the final status of run %s", self.run.id)
            self.recover()

    def recover(self) -> None:
        """Roll back a failed transaction so the run's final status can still be written."""
        try:
            self.db.rollback()
        except Exception:  # pragma: no cover - nothing more can be done
            log.exception("Rollback failed for run %s", self.run.id)

    def fail(self, message: str) -> None:
        self.finish("failed", error=message)
