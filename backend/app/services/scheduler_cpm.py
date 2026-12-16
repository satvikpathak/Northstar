"""Deterministic Critical Path Method (CPM) scheduler.

Pure functions, no I/O. The milestone planner agent proposes *what* has to be done (tasks, effort and
dependencies); this module decides *when*, so dates, slack and the critical path never depend on the model's
arithmetic.

Model:
- Time unit is the working day (Monday-Friday, minus optional holidays).
- The team's daily capacity is ``team_size * weekly_hours / 5`` hours, and a task's duration is
  ``ceil(effort_hours * (1 + buffer_pct/100) / daily_capacity)`` working days (at least 1). Classic CPM
  ignores resource contention between parallel tasks, so ``required_hours`` vs ``capacity_hours`` is reported
  separately as a sanity check on the total workload.
- Forward pass gives earliest start/finish, backward pass from the project finish gives latest start/finish;
  slack = latest start - earliest start; zero-slack tasks are critical.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta


class ScheduleError(ValueError):
    """Invalid plan input: unknown or duplicate keys, a dependency cycle, or impossible parameters."""


@dataclass(frozen=True)
class PlanTask:
    key: str
    title: str
    effort_hours: float
    depends_on: tuple[str, ...] = ()


@dataclass
class ScheduledTask:
    key: str
    title: str
    effort_hours: float
    depends_on: list[str]
    duration_days: int
    earliest_start: int  # working-day offsets from the project start (finish offsets are exclusive)
    earliest_finish: int
    latest_start: int
    latest_finish: int
    slack_days: int
    on_critical_path: bool
    start_date: date
    due_date: date


@dataclass
class ScheduleResult:
    tasks: list[ScheduledTask]  # topological order
    critical_path: list[str]
    project_start: date
    project_finish: date
    deadline: date
    duration_days: int  # working days
    fits_deadline: bool  # finishes by the deadline AND the total effort fits the team's capacity
    finishes_before_deadline: bool  # the CPM finish date alone
    within_capacity: bool
    overrun_days: int  # calendar days past the deadline (0 if it fits)
    daily_capacity_hours: float
    capacity_hours: float  # team hours available from start to deadline
    required_hours: float  # total effort including buffer
    buffer_pct: float
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        for key in ("project_start", "project_finish", "deadline"):
            data[key] = data[key].isoformat()
        for task in data["tasks"]:
            task["start_date"] = task["start_date"].isoformat()
            task["due_date"] = task["due_date"].isoformat()
        return data


# ---------------------------------------------------------------- calendar helpers


def is_workday(day: date, holidays: frozenset[date] = frozenset()) -> bool:
    return day.weekday() < 5 and day not in holidays


def next_workday(day: date, holidays: frozenset[date] = frozenset()) -> date:
    """``day`` itself if it is a working day, otherwise the next working day."""
    while not is_workday(day, holidays):
        day += timedelta(days=1)
    return day


def workday_at(start: date, offset: int, holidays: frozenset[date] = frozenset()) -> date:
    """The working day ``offset`` working days after ``start`` (``start`` must be a working day)."""
    day = start
    remaining = offset
    while remaining > 0:
        day += timedelta(days=1)
        if is_workday(day, holidays):
            remaining -= 1
    return day


def workdays_between(start: date, end: date, holidays: frozenset[date] = frozenset()) -> int:
    """Number of working days in the inclusive range [start, end] (0 if end < start)."""
    if end < start:
        return 0
    count = 0
    day = start
    while day <= end:
        if is_workday(day, holidays):
            count += 1
        day += timedelta(days=1)
    return count


# ---------------------------------------------------------------- graph helpers


def _validate(tasks: Sequence[PlanTask]) -> None:
    if not tasks:
        raise ScheduleError("The plan has no tasks.")
    seen: set[str] = set()
    for task in tasks:
        if not task.key or not task.key.strip():
            raise ScheduleError("Every task needs a non-empty key.")
        if task.key in seen:
            raise ScheduleError(f"Duplicate task key: {task.key}")
        seen.add(task.key)
        if not (task.effort_hours > 0):
            raise ScheduleError(f"Task {task.key} must have positive effort_hours (got {task.effort_hours}).")
    for task in tasks:
        for dep in task.depends_on:
            if dep == task.key:
                raise ScheduleError(f"Task {task.key} depends on itself.")
            if dep not in seen:
                raise ScheduleError(f"Task {task.key} depends on unknown task {dep}.")


def _find_cycle(nodes: set[str], deps: dict[str, tuple[str, ...]]) -> list[str]:
    """Return one cycle (as a closed path) among ``nodes``; called only when a cycle is known to exist."""
    visiting: list[str] = []
    on_stack: set[str] = set()
    done: set[str] = set()

    def dfs(node: str) -> list[str] | None:
        visiting.append(node)
        on_stack.add(node)
        for dep in deps[node]:
            if dep not in nodes or dep in done:
                continue
            if dep in on_stack:
                return visiting[visiting.index(dep) :] + [dep]
            found = dfs(dep)
            if found:
                return found
        on_stack.discard(node)
        visiting.pop()
        done.add(node)
        return None

    for start in sorted(nodes):
        if start not in done:
            cycle = dfs(start)
            if cycle:
                # dfs walks dependency edges (task -> prerequisite); show it in "runs before" order.
                return list(reversed(cycle))
    return sorted(nodes)  # pragma: no cover - defensive


def topological_order(tasks: Sequence[PlanTask]) -> list[str]:
    """Kahn's algorithm, stable with respect to input order. Raises ScheduleError on a cycle."""
    _validate(tasks)
    order_index = {t.key: i for i, t in enumerate(tasks)}
    deps = {t.key: tuple(dict.fromkeys(t.depends_on)) for t in tasks}
    indegree = {key: len(d) for key, d in deps.items()}
    successors: dict[str, list[str]] = {t.key: [] for t in tasks}
    for key, d in deps.items():
        for dep in d:
            successors[dep].append(key)
    ready = sorted((k for k, n in indegree.items() if n == 0), key=order_index.__getitem__)
    order: list[str] = []
    while ready:
        key = ready.pop(0)
        order.append(key)
        for succ in successors[key]:
            indegree[succ] -= 1
            if indegree[succ] == 0:
                ready.append(succ)
                ready.sort(key=order_index.__getitem__)
    if len(order) != len(tasks):
        remaining = {k for k in deps if k not in order}
        cycle = _find_cycle(remaining, deps)
        raise ScheduleError("Dependency cycle: " + " -> ".join(cycle))
    return order


# ---------------------------------------------------------------- scheduler


def duration_days(effort_hours: float, daily_capacity: float, buffer_pct: float = 0.0) -> int:
    hours = effort_hours * (1 + buffer_pct / 100.0)
    return max(1, math.ceil(hours / daily_capacity - 1e-9))


def schedule(
    tasks: Sequence[PlanTask],
    *,
    team_size: int,
    weekly_hours: float,
    start_date: date,
    deadline: date,
    buffer_pct: float = 0.0,
    holidays: Iterable[date] = (),
) -> ScheduleResult:
    """Schedule ``tasks`` with CPM and check the result against ``deadline``."""
    if team_size < 1:
        raise ScheduleError("team_size must be at least 1.")
    if weekly_hours <= 0:
        raise ScheduleError("weekly_hours must be positive.")
    if not 0 <= buffer_pct <= 100:
        raise ScheduleError("buffer_pct must be between 0 and 100.")
    if deadline < start_date:
        raise ScheduleError("The deadline is before the start date.")

    hol = frozenset(holidays)
    order = topological_order(tasks)
    by_key = {t.key: t for t in tasks}
    daily_capacity = team_size * weekly_hours / 5.0
    dur = {t.key: duration_days(t.effort_hours, daily_capacity, buffer_pct) for t in tasks}
    deps = {t.key: tuple(dict.fromkeys(t.depends_on)) for t in tasks}
    successors: dict[str, list[str]] = {k: [] for k in order}
    for key in order:
        for dep in deps[key]:
            successors[dep].append(key)

    es: dict[str, int] = {}
    ef: dict[str, int] = {}
    for key in order:
        es[key] = max((ef[d] for d in deps[key]), default=0)
        ef[key] = es[key] + dur[key]
    project_duration = max(ef.values())

    lf: dict[str, int] = {}
    ls: dict[str, int] = {}
    for key in reversed(order):
        lf[key] = min((ls[s] for s in successors[key]), default=project_duration)
        ls[key] = lf[key] - dur[key]

    first_day = next_workday(start_date, hol)
    slack = {k: ls[k] - es[k] for k in order}
    scheduled = [
        ScheduledTask(
            key=k,
            title=by_key[k].title,
            effort_hours=by_key[k].effort_hours,
            depends_on=list(deps[k]),
            duration_days=dur[k],
            earliest_start=es[k],
            earliest_finish=ef[k],
            latest_start=ls[k],
            latest_finish=lf[k],
            slack_days=slack[k],
            on_critical_path=slack[k] == 0,
            start_date=workday_at(first_day, es[k], hol),
            due_date=workday_at(first_day, ef[k] - 1, hol),
        )
        for k in order
    ]

    critical_path = _critical_path(order, deps, es, ef, slack)
    project_finish = workday_at(first_day, project_duration - 1, hol)
    on_time = project_finish <= deadline
    required = sum(t.effort_hours for t in tasks) * (1 + buffer_pct / 100.0)
    capacity = workdays_between(first_day, deadline, hol) * daily_capacity
    within_capacity = required <= capacity + 1e-9
    warnings: list[str] = []
    if not within_capacity:
        warnings.append(
            f"Total effort ({required:.0f} h) exceeds the team's capacity before the deadline "
            f"({capacity:.0f} h); parallel tasks will compete for the same people."
        )
    return ScheduleResult(
        tasks=scheduled,
        critical_path=critical_path,
        project_start=first_day,
        project_finish=project_finish,
        deadline=deadline,
        duration_days=project_duration,
        fits_deadline=on_time and within_capacity,
        finishes_before_deadline=on_time,
        within_capacity=within_capacity,
        overrun_days=0 if on_time else (project_finish - deadline).days,
        daily_capacity_hours=round(daily_capacity, 2),
        capacity_hours=round(capacity, 1),
        required_hours=round(required, 1),
        buffer_pct=buffer_pct,
        warnings=warnings,
    )


def _critical_path(
    order: list[str],
    deps: dict[str, tuple[str, ...]],
    es: dict[str, int],
    ef: dict[str, int],
    slack: dict[str, int],
) -> list[str]:
    """One longest chain of zero-slack tasks, from the first task to the last."""
    position = {k: i for i, k in enumerate(order)}
    finish = max(ef.values())
    end = next(k for k in order if ef[k] == finish and slack[k] == 0)
    path = [end]
    current = end
    while es[current] > 0:
        preds = [d for d in deps[current] if slack[d] == 0 and ef[d] == es[current]]
        if not preds:  # pragma: no cover - impossible for a zero-slack task with es > 0
            break
        current = min(preds, key=position.__getitem__)
        path.append(current)
    return list(reversed(path))
