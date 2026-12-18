"""Admin tasks from a shell, for the owner (never exposed over HTTP).

Create the first admin account (self-registration can never create one):

    python -m app.cli create-user --email you@uni.edu --name "You" --role admin   # asks for the password

On production run it once against the Neon URL (DATABASE_URL in the environment, see docs/DEPLOYMENT.md). The
password is read from standard input, never from the command line, so it does not end up in shell history or
process lists.

Produce the demo project's outputs with the real agents, once:

    python -m app.cli demo-run --max-usd 2.00

``demo-run`` produces every output of the seeded demo project with the real agents and ML, once:

1. mentor -> scope agent -> accept the scope proposal;
2. mentor -> Dataset Scout -> shortlist the best-fitting datasets (fit scores from the ML reranker);
3. mentor -> planner -> accept the plan proposal;
4. the reviewer on the seeded progress report;
5. one check-in (health rules plus the model-written nudge).

It drives the app's own HTTP routes in process (no lifespan, so no scheduler), so every model call goes
through the normal agent runtime and spend ledger. Guarantees:

- a hard USD cap: a model call is refused once this command's ledger charges (reservations of calls in flight
  included) plus the call's worst-case reservation would pass ``--max-usd``;
- no retries: the client has SDK retries off, and a failed step stops the command (a step whose delegated
  specialist run failed counts as failed, even when the mentor itself finished);
- idempotent: a step whose output already exists is skipped (a waiting proposal from a finished run is
  accepted without a model call), so running it again only does what is missing; outputs of a specialist run
  that did not finish are not reused (the datasets step scouts again, a cut-off run's draft is not accepted);
- it refuses the scripted fake model (LLM_FAKE): the demo outputs must come from the real model;
- it refuses a project holding outputs no agent produced (a database seeded by the old hand-typed seed), since
  skipping those steps would keep the typed rows and present them as real.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Engine, func
from sqlmodel import Session, col, select

from app.agents import fake_llm, llm
from app.agents.schema import upgrade_agent_tables
from app.agents.seed import ensure_agent_configs
from app.auth import create_token, hash_password
from app.config import get_settings
from app.db import engine, init_db
from app.ml.schema import upgrade_ml_tables
from app.models import (
    AgentRun,
    DatasetCandidate,
    Milestone,
    ModelCallLedger,
    Nudge,
    Paper,
    Project,
    Proposal,
    Review,
    Role,
    ScopeVersion,
    Submission,
    User,
)
from app.schemas import clean_line, normalize_email
from app.seeds.demo import DEMO_STUDENT, DEMO_SUBMISSION_TITLE, DEMO_TITLE
from app.seeds.loader import seed_checklists, seed_demo
from app.services import spend_ledger
from app.services.usage_limits import CHARGE, LimitExceeded

# What the "student" asks the mentor in each step. Each names the specialist so the mentor delegates.
SCOPE_ASK = (
    "Please turn our idea into a concrete project scope: delegate to the scope agent so it drafts a scope "
    "proposal (objectives, in and out of scope, deliverables, success metrics, risks, feasibility) "
    "we can accept."
)
DATASETS_ASK = (
    "Please find public datasets and related papers for our project: delegate to the datasets agent so it "
    "searches, verifies the links and saves the best candidates."
)
PLAN_ASK = (
    "Please draft our milestone plan: delegate to the planner agent so it proposes milestones with "
    "dependencies that fit our deadline, for us to accept."
)

EXIT_OK, EXIT_STEP_FAILED, EXIT_REFUSED = 0, 1, 2
MIN_PASSWORD = 12


def _read_password() -> str:
    if sys.stdin.isatty():
        return getpass.getpass("Password: ")
    return sys.stdin.readline().rstrip("\n")


def create_user(email: str, name: str, role: Role) -> int:
    password = _read_password()
    if len(password) < MIN_PASSWORD or len(password.encode()) > 72:
        print(f"error: the password must be {MIN_PASSWORD} to 72 bytes long", file=sys.stderr)
        return 2
    init_db()
    with Session(engine) as session:
        email = normalize_email(email)
        if session.exec(select(User).where(User.email == email)).first() is not None:
            print("error: an account with this email already exists", file=sys.stderr)
            return 2
        user = User(email=email, name=clean_line(name), role=role, password_hash=hash_password(password))
        session.add(user)
        session.commit()
        print(f"created {role.value} account {user.id} ({email})")
    return 0


class StepFailed(Exception):
    pass


@dataclass
class StepResult:
    name: str
    status: str  # done | skipped | failed
    detail: str
    run_ids: list[int] = field(default_factory=list)


def _charged(db: Any, project_id: int, after_id: int) -> float:
    """This command's ledger charges: calls on the project recorded after it started (in flight included)."""
    query = select(func.coalesce(func.sum(CHARGE), 0.0)).where(
        col(ModelCallLedger.kind) == "call",
        col(ModelCallLedger.project_id) == project_id,
        col(ModelCallLedger.id) > after_id,
    )
    return float(db.execute(query).scalar() or 0.0)


@contextmanager
def spend_cap(bind: Engine, project_id: int, after_id: int, max_usd: float) -> Iterator[None]:
    """Refuse every model call that would take this command's ledger charges past ``max_usd``.

    Wraps ``spend_ledger.reserve`` (used by the agent runtime and the check-in), so the daily caps still apply
    as well. Calls are sequential in this command, so the check and the reservation cannot interleave.
    """
    original = spend_ledger.reserve

    def capped(db_bind: Engine, *, amount: float, **kwargs: Any):
        with db_bind.connect() as conn:
            spent = _charged(conn, project_id, after_id)
        if spent + amount > max_usd:
            message = (
                f"demo-run cap: ${spent:.4f} charged, and the next call reserves up to ${amount:.4f}, "
                f"which would pass --max-usd {max_usd:.2f}"
            )
            return None, LimitExceeded(message, 0)
        return original(db_bind, amount=amount, **kwargs)

    spend_ledger.reserve = capped  # type: ignore[assignment]
    try:
        yield
    finally:
        spend_ledger.reserve = original  # type: ignore[assignment]


def _sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for chunk in body.replace("\r\n", "\n").split("\n\n"):
        name, data = None, []
        for line in chunk.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if name and data:
            events.append((name, json.loads("\n".join(data))))
    return events


class DemoRun:
    def __init__(self, project: Project, student: User, out: Callable[[str], None]):
        from fastapi.testclient import TestClient

        from app.main import app

        self.pid = project.id
        self.out = out
        # Not used as a context manager: the API's lifespan (scheduler, warm-up) must not start here.
        self.http = TestClient(app, raise_server_exceptions=True)
        self.headers = {"Authorization": f"Bearer {create_token(student)}"}

    def _url(self, path: str) -> str:
        return f"/api/projects/{self.pid}{path}"

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        # Each TestClient request runs on a new event loop; the cached Anthropic client's pooled connections
        # belong to the loop that opened them, so every request starts with a fresh client.
        llm.forget_client()
        return getattr(self.http, method)(self._url(path), headers=self.headers, **kwargs)

    def _ok(self, response: Any, what: str) -> Any:
        if response.status_code >= 400:
            raise StepFailed(f"{what}: HTTP {response.status_code} {response.text[:300]}")
        return response

    def _stream(self, path: str, body: dict[str, Any], what: str) -> tuple[list[int], dict[str, Any]]:
        """POST an SSE route; returns (every run id started, the top run's run_finished data)."""
        events = _sse_events(self._ok(self._call("post", path, json=body), what).text)
        started = [d["run_id"] for name, d in events if name == "run_started"]
        top = started[0] if started else None
        finished = next((d for name, d in events if name == "run_finished" and d.get("run_id") == top), {})
        if finished.get("status") != "done":
            reason = finished.get("error") or finished.get("status") or "no run finished"
            raise StepFailed(f"{what}: run {top} did not finish ({reason})")
        # A delegated specialist that failed (a cap, an API error, its step limit) can leave partial outputs
        # while the mentor itself still finishes; keeping them would present a cut-off run as the demo result.
        # Deliberately strict: a failed child fails the step even if the mentor re-delegated successfully,
        # because the failed run's partial rows (saved datasets, papers) stay in the database either way.
        unfinished = [
            d
            for name, d in events
            if name == "run_finished" and d.get("run_id") != top and d.get("status") != "done"
        ]
        if unfinished:
            reasons = "; ".join(
                f"run {d.get('run_id')} {d.get('status')} ({d.get('error') or 'no error recorded'})"
                for d in unfinished
            )
            raise StepFailed(f"{what}: a delegated run did not finish: {reasons}")
        return started, finished

    def _mentor(self, message: str, what: str) -> list[int]:
        runs, _ = self._stream("/chat", {"message": message, "agent": "mentor"}, what)
        return runs

    def _draft(self, db: Session, kind: str) -> Proposal | None:
        """The newest waiting proposal of this kind whose agent run finished (never a cut-off run's draft)."""
        return db.exec(
            select(Proposal)
            .join(AgentRun, col(AgentRun.id) == col(Proposal.run_id))
            .where(
                Proposal.project_id == self.pid,
                Proposal.kind == kind,
                Proposal.status == "draft",
                AgentRun.status == "done",
            )
            .order_by(col(Proposal.id).desc())
        ).first()

    def _accept_proposal(self, kind: str, ask: str, what: str) -> tuple[str, list[int]]:
        runs: list[int] = []
        with Session(engine) as db:
            draft = self._draft(db, kind)
        if draft is None:
            runs = self._mentor(ask, what)
            with Session(engine) as db:
                draft = self._draft(db, kind)
            if draft is None:
                raise StepFailed(f"{what}: the agents finished without a {kind} proposal (runs {runs})")
        self._ok(self._call("post", f"/proposals/{draft.id}/accept"), what)
        return f"accepted {kind} proposal #{draft.id}", runs

    # ---------------------------------------------------------------- steps

    def scope(self) -> StepResult:
        with Session(engine) as db:
            accepted = db.exec(
                select(ScopeVersion).where(ScopeVersion.project_id == self.pid, ScopeVersion.accepted)
            ).first()
        if accepted is not None:
            return StepResult("scope", "skipped", f"scope v{accepted.version} already accepted")
        detail, runs = self._accept_proposal("scope", SCOPE_ASK, "scope")
        return StepResult("scope", "done", detail, runs)

    def datasets(self, shortlist: int) -> StepResult:
        with Session(engine) as db:
            listed = db.exec(select(DatasetCandidate).where(DatasetCandidate.project_id == self.pid)).all()
        if any(d.status == "shortlisted" for d in listed):
            return StepResult("datasets", "skipped", "a dataset is already shortlisted")
        with Session(engine) as db:
            scouted = db.exec(
                select(AgentRun.id).where(
                    AgentRun.project_id == self.pid, AgentRun.agent == "datasets", AgentRun.status == "done"
                )
            ).first()
        runs: list[int] = []
        if not listed or scouted is None:  # a cut-off Scout's partial list is not the demo's result
            runs = self._mentor(DATASETS_ASK, "datasets")
        ranked = self._ok(self._call("get", "/datasets"), "datasets").json()
        if not ranked:
            raise StepFailed(f"datasets: the agents saved no dataset (runs {runs})")
        picked = ranked[:shortlist]  # the API orders by fit score, highest first
        guessed = [d["name"] for d in picked if d.get("score_source") != "ml"]
        if guessed:  # the encoder did not load or rescoring failed: the order is the agent's own guess
            raise StepFailed(f"datasets: no ML fit score for {', '.join(guessed)} (runs {runs})")
        for d in picked:
            self._ok(self._call("patch", f"/datasets/{d['id']}", json={"status": "shortlisted"}), "datasets")
        names = ", ".join(f"{d['name']} (fit {d['fit_score']}, {d.get('score_source')})" for d in picked)
        return StepResult("datasets", "done", f"shortlisted {names}", runs)

    def plan(self) -> StepResult:
        with Session(engine) as db:
            planned = db.exec(select(Milestone.id).where(Milestone.project_id == self.pid)).first()
        if planned is not None:
            return StepResult("plan", "skipped", "the project already has milestones")
        detail, runs = self._accept_proposal("plan", PLAN_ASK, "plan")
        return StepResult("plan", "done", detail, runs)

    def review(self) -> StepResult:
        with Session(engine) as db:
            submission = db.exec(  # the seeded report, not something uploaded to the demo project since
                select(Submission)
                .where(Submission.project_id == self.pid, Submission.title == DEMO_SUBMISSION_TITLE)
                .order_by(col(Submission.id))
            ).first()
            if submission is None:
                raise StepFailed(f"review: the seeded submission {DEMO_SUBMISSION_TITLE!r} is missing")
            done = db.exec(
                select(Review).where(Review.submission_id == submission.id, Review.status == "done")
            ).first()
        if done is not None:
            return StepResult(
                "review", "skipped", f"submission #{submission.id} already has review #{done.id}"
            )
        runs, _ = self._stream(f"/submissions/{submission.id}/review", {}, "review")
        with Session(engine) as db:
            review = db.exec(
                select(Review).where(Review.submission_id == submission.id).order_by(col(Review.id).desc())
            ).first()
        if review is None or review.status != "done":
            raise StepFailed(f"review: the reviewer did not finalise a review (runs {runs})")
        return StepResult(
            "review", "done", f"review #{review.id}: {review.overall_score}/100, {review.verdict}", runs
        )

    def checkin(self) -> StepResult:
        with Session(engine) as db:
            nudges = db.exec(select(Nudge).where(Nudge.project_id == self.pid, Nudge.kind == "checkin")).all()
            before = db.exec(select(func.max(AgentRun.id))).one() or 0
        if any((n.data or {}).get("source") == "llm" for n in nudges):
            return StepResult("checkin", "skipped", "a model-written check-in already exists")
        nudge = self._ok(self._call("post", "/checkin"), "checkin").json()
        with Session(engine) as db:
            runs = list(
                db.exec(
                    select(AgentRun.id).where(
                        AgentRun.project_id == self.pid,
                        AgentRun.trigger == "checkin",
                        col(AgentRun.id) > before,
                    )
                ).all()
            )
        source = (nudge.get("data") or {}).get("source")
        if source != "llm":  # the template fallback: the model call failed or was refused by a cap
            raise StepFailed(f"checkin: the nudge fell back to the template (runs {runs})")
        return StepResult("checkin", "done", f"nudge #{nudge['id']}: {nudge['health']}", runs)


def untraced_outputs(db: Session, project_id: int) -> list[str]:
    """Outputs on the project that no agent run produced (rows typed by the old demo seed).

    demo-run skips a step whose output exists, so such rows would be kept and look real; it refuses instead.
    """

    def accepted(kind: str) -> bool:
        return (
            db.exec(
                select(Proposal.id).where(
                    Proposal.project_id == project_id, Proposal.kind == kind, Proposal.status == "accepted"
                )
            ).first()
            is not None
        )

    def exists(query: Any) -> bool:
        return db.exec(query.limit(1)).first() is not None

    found = []
    if exists(select(ScopeVersion.id).where(ScopeVersion.project_id == project_id)) and not accepted("scope"):
        found.append("a scope no accepted proposal produced")
    if exists(select(Milestone.id).where(Milestone.project_id == project_id)) and not accepted("plan"):
        found.append("milestones no accepted plan produced")
    saved = exists(select(DatasetCandidate.id).where(DatasetCandidate.project_id == project_id)) or exists(
        select(Paper.id).where(Paper.project_id == project_id)
    )
    scouted = exists(
        select(AgentRun.id).where(AgentRun.project_id == project_id, AgentRun.agent == "datasets")
    )
    if saved and not scouted:
        found.append("datasets or papers no Dataset Scout run saved")
    if exists(select(Review.id).where(Review.project_id == project_id, col(Review.run_id).is_(None))):
        found.append("a review with no reviewer run")
    nudges = db.exec(select(Nudge).where(Nudge.project_id == project_id)).all()
    if any("source" not in (n.data or {}) for n in nudges):
        found.append("a nudge no check-in wrote")
    return found


def _bootstrap(out: Callable[[str], None]) -> None:
    init_db()
    upgrade_agent_tables(engine)
    upgrade_ml_tables(engine)
    spend_ledger.backfill_from_runs(engine)
    with Session(engine) as session:
        seed_checklists(session)
        if not get_settings().is_production and seed_demo(session):
            out("Seeded the demo inputs (empty database).")
        ensure_agent_configs(session)


def _summary(
    out: Callable[[str], None],
    results: list[StepResult],
    start_run: int,
    start_ledger: int,
    pid: int,
    cap: float,
) -> None:
    out("")
    out(f"{'step':<9} {'status':<8} detail")
    for r in results:
        out(f"{r.name:<9} {r.status:<8} {r.detail}")
    with Session(engine) as db:
        runs = db.exec(
            select(AgentRun)
            .where(AgentRun.project_id == pid, col(AgentRun.id) > start_run)
            .order_by(col(AgentRun.id))
        ).all()
        charged = _charged(db, pid, start_ledger)
    out("")
    out(
        f"{'run':>5} {'agent':<9} {'trigger':<9} {'model':<20} {'status':<10} {'in':>8} {'out':>7} {'usd':>9}"
    )
    for r in runs:
        out(
            f"{r.id:>5} {r.agent:<9} {r.trigger:<9} {r.model:<20} {r.status:<10} "
            f"{r.input_tokens:>8} {r.output_tokens:>7} {r.cost_usd:>9.4f}"
        )
    total = sum(r.cost_usd for r in runs)
    out(
        f"Total: {len(runs)} run(s), ${total:.4f} by the runs; "
        f"${charged:.4f} charged in the spend ledger (cap ${cap:.2f})."
    )


def demo_run(
    max_usd: float,
    shortlist: int = 2,
    out: Callable[[str], None] = print,
    max_tokens: int | None = None,
) -> int:
    if fake_llm.fake_enabled():
        out(
            "Refusing to run: LLM_FAKE is on. The demo outputs must come from the real model; unset LLM_FAKE."
        )
        return EXIT_REFUSED
    if max_usd <= 0:
        out("Refusing to run: --max-usd must be above 0.")
        return EXIT_REFUSED
    if not llm.llm_configured():
        out(f"Refusing to run: {llm.MISSING_KEY_MESSAGE}")
        return EXIT_REFUSED
    if llm.is_scripted(llm.get_client()):
        out("Refusing to run: the scripted fake model is installed. The demo needs the real model.")
        return EXIT_REFUSED
    _bootstrap(out)
    # This owner command runs on the owner's key from the environment. The web app never does: there a
    # run uses the signed-in user's own key or replays a recording. Installed for this process only.
    ours = not llm.factory_installed()  # a test may have installed its own billed fake
    if ours:
        llm.set_client_factory(llm.server_client)
    try:
        return _demo_run(out, max_usd, shortlist, max_tokens)
    finally:
        if ours:
            llm.set_client_factory(None)


def _demo_run(out: Callable[[str], None], max_usd: float, shortlist: int, max_tokens: int | None) -> int:
    with Session(engine) as db:
        student = db.exec(select(User).where(User.email == DEMO_STUDENT)).first()
        project = (
            db.exec(
                select(Project).where(Project.owner_id == student.id, Project.title == DEMO_TITLE)
            ).first()
            if student
            else None
        )
        if student is None or project is None:
            out(
                f"Refusing to run: no demo project {DEMO_TITLE!r} owned by {DEMO_STUDENT} "
                "(seed it on an empty database)."
            )
            return EXIT_REFUSED
        typed = untraced_outputs(db, project.id)
        if typed:
            out(
                "Refusing to run: the demo project holds outputs no agent produced ("
                + "; ".join(typed)
                + "). It was seeded by an older version: delete the demo database, start the API with "
                "SEED_DEMO=true on the empty database, then run demo-run again."
            )
            return EXIT_REFUSED
        start_run = db.exec(select(func.max(AgentRun.id))).one() or 0
        start_ledger = db.exec(select(func.max(ModelCallLedger.id))).one() or 0
    settings = get_settings()
    configured_tokens = settings.agent_max_tokens
    if max_tokens is not None:
        settings.agent_max_tokens = max_tokens  # this process only; restored below
    out(
        f"demo-run on project #{project.id} {project.title!r}, cap ${max_usd:.2f}. Every model call first "
        f"reserves its worst case ({settings.agent_max_tokens} output tokens) and is refused if that would "
        "pass the cap; other use of this project during the run counts too."
    )
    runner = DemoRun(project, student, out)
    steps: list[tuple[str, Callable[[], StepResult]]] = [
        ("scope", runner.scope),
        ("datasets", lambda: runner.datasets(shortlist)),
        ("plan", runner.plan),
        ("review", runner.review),
        ("checkin", runner.checkin),
    ]
    results: list[StepResult] = []
    code = EXIT_OK
    with spend_cap(engine, project.id, start_ledger, max_usd):
        try:
            for name, step in steps:
                try:
                    result = step()
                except StepFailed as exc:
                    results.append(StepResult(name, "failed", str(exc)))
                    code = EXIT_STEP_FAILED
                    break  # no retries, and later steps build on this one
                results.append(result)
                out(f"{result.name}: {result.status} - {result.detail}")
        finally:
            settings.agent_max_tokens = configured_tokens
            llm.forget_client()
    _summary(out, results, start_run, start_ledger, project.id, max_usd)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user", help="create an account; the password is read from stdin")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=[r.value for r in Role], default=Role.admin.value)
    demo = sub.add_parser("demo-run", help="Produce the demo project's outputs with the real agents, once")
    demo.add_argument("--max-usd", type=float, required=True, help="Hard cap on this command's model spend")
    demo.add_argument("--shortlist", type=int, default=2, help="How many top-fit datasets to shortlist")
    demo.add_argument(
        "--max-tokens",
        type=int,
        default=None,
        help="Output cap per agent model call for this run (default AGENT_MAX_TOKENS); lower values reserve "
        "less of --max-usd per call",
    )
    args = parser.parse_args(argv)
    if args.command == "create-user":
        return create_user(args.email, args.name, Role(args.role))
    if args.command == "demo-run":
        tokens = max(args.max_tokens, 1000) if args.max_tokens is not None else None
        return demo_run(args.max_usd, shortlist=max(args.shortlist, 1), max_tokens=tokens)
    return EXIT_REFUSED  # pragma: no cover - argparse rejects unknown commands


if __name__ == "__main__":
    sys.exit(main())
