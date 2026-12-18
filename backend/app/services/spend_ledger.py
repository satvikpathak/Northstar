"""Spend ledger: every model call reserves its worst-case cost before it is sent and settles to its real cost.

Why a ledger and not ``agent_run.cost_usd``: runs are deleted with their project, a run can cross midnight
UTC, a call cut off by a client disconnect never reports usage, and two runs checking "spent < cap" at the
same moment both pass. The ledger (``model_call_ledger``) fixes all four:

- rows are content-free and have no foreign keys, so deleting a project or run keeps them;
- each call is dated when it is sent, so a run that crosses midnight pays into the new day;
- a call is reserved before it is sent and, if it never settles normally (disconnect, cancel, a failure
  after output began), the reservation is kept as its charge;
- the check and the reservation happen in one short transaction under a lock (a process lock, plus
  ``pg_advisory_xact_lock`` on Postgres or ``BEGIN IMMEDIATE`` on a SQLite file), so concurrent calls are
  admitted one at a time and their reservations together never pass a cap.

A call is charged ``reserved_usd`` while ``reserved`` and ``actual_usd`` once ``settled``. Only a call the
API refused outright when the stream was opened (a 400, 401, 403, 404, 413, 422 or 429) settles at $0. A
network failure, a timeout or a 5xx keeps the reservation: the API may have processed the request.

The reservation is meant to be an upper bound on the call's cost:

- input: the ``count_tokens`` result plus a margin when the endpoint answers (it is free), otherwise one
  token per character of the JSON-encoded request (every token is at least one byte, and the encoding
  writes each non-ASCII character as at least 6 characters), priced as a cache write, the dearest input;
- output: ``max_tokens``;
- a model with server-side refusal fallbacks also reserves a second attempt (input and output) at the
  dearest fallback price, since a declined attempt and its fallback are both billed.

Remaining limits, stated plainly: ``count_tokens`` is the API's own estimate for the primary model, so the
margin is a guard and not a proof (a refusal fallback model may tokenize the same input into more tokens).
The per-request overhead the API adds (tool-use system prompt, thinking setup) is only covered by that
margin or by the byte bound's slack. If a call still settles above its reservation, settle logs it, the
true cost is recorded, and every later call that day is refused once the spend has reached a cap, so a cap
can be passed by at most that one call's overrun.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import threading
from collections import OrderedDict
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine, insert, text, update
from sqlmodel import Session, col, select

from app.agents.llm import FALLBACK_MODELS
from app.agents.pricing import FALLBACK_PRICES, PRICES, Price
from app.models import AgentRun, ModelCallLedger, User, utcnow
from app.services.limit_boost import effective_limit
from app.services.usage_limits import (
    LimitExceeded,
    global_budget_message,
    project_budget_message,
    spent_since,
    start_of_utc_day,
    until_utc_midnight,
    user_rate_exceeded,
)

log = logging.getLogger(__name__)

clock = utcnow  # the call time; tests replace it to cross midnight

# Input bound without a count: one token per character of the JSON-encoded request (see the module notes).
CHARS_PER_TOKEN = 1
# Margin on a count_tokens result: 10% plus a fixed allowance for the overhead the API adds to a request.
COUNT_MARGIN = 1.10
COUNT_ALLOWANCE = 2_000
COUNT_TIMEOUT_S = 10.0
_COUNT_CACHE: OrderedDict[str, int] = OrderedDict()  # request shape hash -> counted input tokens
_COUNT_CACHE_SIZE = 256
ADVISORY_LOCK_KEY = 72_016_120  # any constant shared by every API process
_PROCESS_LOCK = threading.Lock()
_MOST_EXPENSIVE = Price(
    input=max(p.input for p in (*PRICES.values(), *FALLBACK_PRICES.values())),
    output=max(p.output for p in (*PRICES.values(), *FALLBACK_PRICES.values())),
    cache_read=0.0,
)


def _price(model: str) -> Price:
    from app.agents.providers.catalog import model_price

    return PRICES.get(model) or FALLBACK_PRICES.get(model) or model_price(model) or _MOST_EXPENSIVE


_DEAREST_FALLBACK = Price(
    input=max(p.input for p in FALLBACK_PRICES.values()),
    output=max(p.output for p in FALLBACK_PRICES.values()),
    cache_read=0.0,
)


def _rates(model: str) -> tuple[float, float]:
    """(input as a cache write, output) in USD per million tokens, summed over every billed attempt."""
    price = _price(model)
    write, out = price.cache_write, price.output
    if model in FALLBACK_MODELS:  # a declined attempt plus the fallback attempt
        write += _DEAREST_FALLBACK.cache_write
        out += _DEAREST_FALLBACK.output
    return write, out


def least_reservation(model: str, max_tokens: int) -> float:
    """A lower bound on any call's reservation: its ``max_tokens`` output, on every attempt it may bill."""
    return max_tokens * _rates(model)[1] / 1_000_000


def _sized(request: dict[str, Any]) -> dict[str, Any]:
    return {key: request.get(key) for key in ("system", "tools", "messages")}


def _cost(model: str, input_tokens: int, request: dict[str, Any]) -> float:
    write, out = _rates(model)
    return (input_tokens * write + int(request.get("max_tokens") or 0) * out) / 1_000_000


def worst_case_cost(model: str, request: dict[str, Any]) -> float:
    """The call's bound without a token count: one token per character of the JSON-encoded input."""
    input_tokens = math.ceil(len(json.dumps(_sized(request), default=str)) / CHARS_PER_TOKEN)
    return _cost(model, input_tokens, request)


def counted_bound(counted: int) -> int:
    """The input tokens to reserve for a ``count_tokens`` result."""
    return math.ceil(counted * COUNT_MARGIN) + COUNT_ALLOWANCE


async def reservation(client: Any, model: str, request: dict[str, Any]) -> float:
    """The amount to reserve for ``request``: the counted input if ``count_tokens`` answers, else the bound.

    Counts are cached per request shape (model, system, tools, messages, thinking). Any failure of the count
    (no such method on a test client, a network error, a timeout) falls back to ``worst_case_cost``.
    """
    fields = {
        key: request[key] for key in ("model", "system", "tools", "messages", "thinking") if key in request
    }
    fields.setdefault("model", model)
    if not callable(getattr(getattr(client, "messages", None), "count_tokens", None)):
        return worst_case_cost(model, request)  # OpenAI and Gemini clients: no free count, use the bound
    key = hashlib.sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()
    counted = _COUNT_CACHE.get(key)
    if counted is None:
        try:
            result = await asyncio.wait_for(client.messages.count_tokens(**fields), COUNT_TIMEOUT_S)
            counted = int(result.input_tokens)
        except Exception as exc:  # noqa: BLE001 - any failure means "no count"; the byte bound is safe
            # A warning: the byte bound is several times the count and can keep long conversations out.
            log.warning("count_tokens unavailable (%s); reserving by the byte bound", type(exc).__name__)
            return worst_case_cost(model, request)
        _COUNT_CACHE[key] = counted
        while len(_COUNT_CACHE) > _COUNT_CACHE_SIZE:
            _COUNT_CACHE.popitem(last=False)
    return _cost(model, counted_bound(counted), request)


class _locked:  # noqa: N801 - a context manager used like ``with _locked(engine) as conn``
    """A connection holding the ledger lock for one short transaction, committed on a clean exit."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def __enter__(self):
        _PROCESS_LOCK.__enter__()
        self.conn = None
        try:
            self.conn = self.engine.connect()
            dialect = self.conn.dialect.name
            if dialect == "postgresql":
                self.conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK_KEY})
            elif dialect == "sqlite" and self.engine.url.database not in (None, "", ":memory:"):
                self.conn.exec_driver_sql("BEGIN IMMEDIATE")  # the write lock, taken before reading
        except BaseException:
            try:
                if self.conn is not None:
                    self.conn.close()
            finally:
                _PROCESS_LOCK.__exit__(None, None, None)
            raise
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        try:
            try:
                if exc_type is None:
                    self.conn.commit()
                else:
                    self.conn.rollback()
            finally:
                self.conn.close()
        finally:
            _PROCESS_LOCK.__exit__(None, None, None)
        return False


def _live_user(conn: Any, user_id: int | None) -> int | None:
    """The user id to record: None once the account is gone.

    A run can still be streaming while its user deletes the account. Read under the ledger lock, which the
    account deletion also takes (unlink_user), so a deletion either commits before this check (no account:
    None) or runs its unlink after this row is committed (the unlink nulls it).
    """
    if user_id is None:
        return None
    return user_id if conn.execute(select(User.id).where(col(User.id) == user_id)).first() else None


def reserve(
    engine: Engine,
    *,
    model: str,
    amount: float,
    project_id: int | None,
    user_id: int | None,
    run_id: int | None = None,
    include_global: bool = True,
) -> tuple[int | None, LimitExceeded | None]:
    """Reserve ``amount`` for one call: ``(entry_id, None)``, or ``(None, problem)`` if a cap would pass.

    ``include_global=False`` marks a call on the user's own key: it skips the shared global cap and is
    recorded with ``own_key`` so it never counts towards that cap either."""
    with _locked(engine) as conn:
        now = clock()  # after the lock: a call that waited across midnight counts on the new day
        start = start_of_utc_day(now)
        global_cap = effective_limit("max_daily_cost_usd_global", now)
        # The global cap protects a shared server key; a call on the user's own key skips it.
        if include_global and global_cap > 0:
            spent = spent_since(conn, start)
            if spent + amount > global_cap:
                log.warning(
                    "Global daily AI budget: $%.2f spent, a call reserving $%.2f would pass $%.2f",
                    spent,
                    amount,
                    global_cap,
                )
                return None, LimitExceeded(global_budget_message(), until_utc_midnight(now))
        project_cap = effective_limit("max_daily_cost_usd_per_project", now)
        if project_id is not None and project_cap > 0:
            spent = spent_since(conn, start, project_id)
            if spent + amount > project_cap:
                message = project_budget_message(spent, project_cap, amount)
                return None, LimitExceeded(message, until_utc_midnight(now))
        result = conn.execute(
            insert(ModelCallLedger).values(
                created_at=now,
                kind="call",
                user_id=_live_user(conn, user_id),
                project_id=project_id,
                run_id=run_id,
                model=model,
                status="reserved",
                reserved_usd=amount,
                actual_usd=0.0,
                own_key=not include_global,
            )
        )
        return int(result.inserted_primary_key[0]), None


def settle(engine: Engine, entry_id: int, actual_usd: float | None) -> None:
    """Record a call's real cost; ``None`` (no usage known) keeps the reservation as the charge."""
    values: dict[str, Any] = {"status": "settled"}
    values["actual_usd"] = ModelCallLedger.reserved_usd if actual_usd is None else actual_usd
    with engine.begin() as conn:
        conn.execute(update(ModelCallLedger).where(col(ModelCallLedger.id) == entry_id).values(**values))
        if actual_usd is not None:
            reserved = conn.execute(
                select(ModelCallLedger.reserved_usd).where(col(ModelCallLedger.id) == entry_id)
            ).scalar_one_or_none()
            if reserved is not None and actual_usd > reserved:
                # The bound was wrong. The true cost is recorded, and the caps refuse every later call today
                # once the spend reaches them, so the overrun is limited to this call.
                log.warning(
                    "Model call %s cost $%.4f, above its reservation of $%.4f", entry_id, actual_usd, reserved
                )


def claim_run_slot(engine: Engine, *, user_id: int | None, project_id: int | None) -> LimitExceeded | None:
    """Check the user's hourly run limit and count this run, in one locked step: the problem, or None.

    Checking and counting separately let two requests at ``limit - 1`` both start.
    """
    if user_id is None:
        return None
    with _locked(engine) as conn:
        now = clock()
        problem = user_rate_exceeded(conn, user_id, now)  # type: ignore[arg-type]
        if problem is not None:
            return problem
        conn.execute(
            insert(ModelCallLedger).values(
                created_at=now,
                kind="run_start",
                user_id=_live_user(conn, user_id),
                project_id=project_id,
                status="settled",
            )
        )
        return None


def backfill_from_runs(engine: Engine) -> int:
    """Seed an empty ledger from ``agent_run`` once (the first start after the ledger was added).

    Copies today's run costs (dated at run start) and the last hour's top-level run starts, so the caps do
    not reset on the day this ships. The emptiness check and the copy run under the ledger lock, so API
    processes starting together copy the runs once. Does nothing once the ledger has any row. Returns the
    rows added.
    """
    with _locked(engine) as conn:
        if conn.execute(select(ModelCallLedger.id).limit(1)).first() is not None:
            return 0
        now = clock()
        rows: list[dict[str, Any]] = []
        run = AgentRun.__table__.c  # type: ignore[attr-defined]
        for r in conn.execute(
            select(run.id, run.started_at, run.user_id, run.project_id, run.model, run.cost_usd).where(
                run.started_at >= start_of_utc_day(now), run.cost_usd > 0
            )
        ):
            rows.append(
                {
                    "created_at": r.started_at,
                    "kind": "call",
                    "user_id": r.user_id,
                    "project_id": r.project_id,
                    "run_id": r.id,
                    "model": r.model,
                    "status": "settled",
                    "reserved_usd": r.cost_usd,
                    "actual_usd": r.cost_usd,
                }
            )
        for r in conn.execute(
            select(run.id, run.started_at, run.user_id, run.project_id).where(
                run.parent_run_id.is_(None),
                run.user_id.is_not(None),
                run.started_at >= now - timedelta(hours=1),
            )
        ):
            rows.append(
                {
                    "created_at": r.started_at,
                    "kind": "run_start",
                    "user_id": r.user_id,
                    "project_id": r.project_id,
                    "run_id": r.id,
                    "model": "",
                    "status": "settled",
                    "reserved_usd": 0.0,
                    "actual_usd": 0.0,
                }
            )
        if rows:
            conn.execute(insert(ModelCallLedger), rows)
            log.info("Seeded the spend ledger with %s row(s) from agent_run", len(rows))
        return len(rows)


def unlink_user(session: Session, user_id: int) -> None:
    """Account erasure, inside the caller's transaction (DELETE /api/account commits it): keep the spend
    (non-personal accounting of the API key) but drop the link to the user.

    Takes the ledger lock first (Postgres: held until the caller commits), so a call that a still-streaming
    run reserves at the same moment either lands before this update (and is nulled by it) or waits and then
    finds the account gone (_live_user). On SQLite the database write lock gives the same order.
    """
    if session.get_bind().dialect.name == "postgresql":
        session.exec(text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=ADVISORY_LOCK_KEY))  # type: ignore[call-overload]
    session.exec(  # type: ignore[call-overload]
        update(ModelCallLedger).where(col(ModelCallLedger.user_id) == user_id).values(user_id=None)
    )
