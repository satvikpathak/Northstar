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

A call is charged ``reserved_usd`` while ``reserved`` and ``actual_usd`` once ``settled``. A call the API
rejected before any output (an HTTP error or a network failure on opening the stream) settles at $0, since
the API does not bill it. A call a refusal fallback re-ran can settle above its reservation (both attempts
are billed); that is the one case where a cap can be passed, by at most that call.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine, insert, text, update
from sqlmodel import Session, col, select

from app.agents.pricing import FALLBACK_PRICES, PRICES, Price
from app.config import get_settings
from app.models import AgentRun, ModelCallLedger, utcnow
from app.services.usage_limits import (
    LimitExceeded,
    global_budget_message,
    project_budget_message,
    spent_since,
    start_of_utc_day,
    until_utc_midnight,
)

log = logging.getLogger(__name__)

clock = utcnow  # the call time; tests replace it to cross midnight

# Characters per token for the reservation's input estimate. Real prompts run ~4 characters per token, so 3
# overestimates the input on purpose.
CHARS_PER_TOKEN = 3
ADVISORY_LOCK_KEY = 72_016_120  # any constant shared by every API process
_PROCESS_LOCK = threading.Lock()
_MOST_EXPENSIVE = Price(
    input=max(p.input for p in (*PRICES.values(), *FALLBACK_PRICES.values())),
    output=max(p.output for p in (*PRICES.values(), *FALLBACK_PRICES.values())),
    cache_read=0.0,
)


def _price(model: str) -> Price:
    return PRICES.get(model) or FALLBACK_PRICES.get(model) or _MOST_EXPENSIVE


def least_reservation(model: str, max_tokens: int) -> float:
    """A lower bound on any call's reservation: its ``max_tokens`` output alone."""
    return max_tokens * _price(model).output / 1_000_000


def worst_case_cost(model: str, request: dict[str, Any]) -> float:
    """The most a call can cost: its estimated input at the cache-write price plus ``max_tokens`` output."""
    price = _price(model)
    sized = {key: request.get(key) for key in ("system", "tools", "messages")}
    input_tokens = math.ceil(len(json.dumps(sized, default=str)) / CHARS_PER_TOKEN)
    output_tokens = int(request.get("max_tokens") or 0)
    return (input_tokens * price.cache_write + output_tokens * price.output) / 1_000_000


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


def reserve(
    engine: Engine,
    *,
    model: str,
    amount: float,
    project_id: int | None,
    user_id: int | None,
    run_id: int | None = None,
) -> tuple[int | None, LimitExceeded | None]:
    """Reserve ``amount`` for one call: ``(entry_id, None)``, or ``(None, problem)`` if a cap would pass."""
    settings = get_settings()
    now = clock()
    start = start_of_utc_day(now)
    with _locked(engine) as conn:
        global_cap = settings.max_daily_cost_usd_global
        if global_cap > 0:
            spent = spent_since(conn, start)
            if spent + amount > global_cap:
                log.warning(
                    "Global daily AI budget: $%.2f spent, a call reserving $%.2f would pass $%.2f",
                    spent,
                    amount,
                    global_cap,
                )
                return None, LimitExceeded(global_budget_message(), until_utc_midnight(now))
        project_cap = settings.max_daily_cost_usd_per_project
        if project_id is not None and project_cap > 0:
            spent = spent_since(conn, start, project_id)
            if spent + amount > project_cap:
                message = project_budget_message(spent, project_cap, amount)
                return None, LimitExceeded(message, until_utc_midnight(now))
        result = conn.execute(
            insert(ModelCallLedger).values(
                created_at=now,
                kind="call",
                user_id=user_id,
                project_id=project_id,
                run_id=run_id,
                model=model,
                status="reserved",
                reserved_usd=amount,
                actual_usd=0.0,
            )
        )
        return int(result.inserted_primary_key[0]), None


def settle(engine: Engine, entry_id: int, actual_usd: float | None) -> None:
    """Record a call's real cost; ``None`` (no usage known) keeps the reservation as the charge."""
    values: dict[str, Any] = {"status": "settled"}
    values["actual_usd"] = ModelCallLedger.reserved_usd if actual_usd is None else actual_usd
    with engine.begin() as conn:
        conn.execute(update(ModelCallLedger).where(col(ModelCallLedger.id) == entry_id).values(**values))


def record_run_start(
    session: Session, *, user_id: int | None, project_id: int | None, run_id: int | None
) -> None:
    """Count a top-level run towards the user's hourly limit (added to ``session``; the caller commits)."""
    if user_id is None:
        return
    session.add(
        ModelCallLedger(
            created_at=clock(), kind="run_start", user_id=user_id, project_id=project_id, run_id=run_id
        )
    )


def backfill_from_runs(session: Session) -> int:
    """Seed an empty ledger from ``agent_run`` once (the first start after the ledger was added).

    Copies today's run costs (dated at run start) and the last hour's top-level run starts, so the caps do
    not reset on the day this ships. Does nothing once the ledger has any row. Returns the rows added.
    """
    if session.exec(select(ModelCallLedger.id).limit(1)).first() is not None:
        return 0
    now = clock()
    rows: list[ModelCallLedger] = []
    for run in session.exec(
        select(AgentRun).where(col(AgentRun.started_at) >= start_of_utc_day(now), col(AgentRun.cost_usd) > 0)
    ):
        rows.append(
            ModelCallLedger(
                created_at=run.started_at,
                kind="call",
                user_id=run.user_id,
                project_id=run.project_id,
                run_id=run.id,
                model=run.model,
                status="settled",
                reserved_usd=run.cost_usd,
                actual_usd=run.cost_usd,
            )
        )
    for run in session.exec(
        select(AgentRun).where(
            col(AgentRun.parent_run_id).is_(None),
            col(AgentRun.user_id).is_not(None),
            col(AgentRun.started_at) >= now - timedelta(hours=1),
        )
    ):
        rows.append(
            ModelCallLedger(
                created_at=run.started_at,
                kind="run_start",
                user_id=run.user_id,
                project_id=run.project_id,
                run_id=run.id,
            )
        )
    session.add_all(rows)
    session.commit()
    if rows:
        log.info("Seeded the spend ledger with %s row(s) from agent_run", len(rows))
    return len(rows)


def forget_user(session: Session, user_id: int) -> None:
    """Account erasure: keep the spend (non-personal accounting of the key), drop the link to the user."""
    session.exec(  # type: ignore[call-overload]
        update(ModelCallLedger).where(col(ModelCallLedger.user_id) == user_id).values(user_id=None)
    )
    session.commit()
