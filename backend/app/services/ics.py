"""iCalendar (RFC 5545) export of a project plan: one all-day VEVENT per milestone."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta

from app.models import Milestone, Project

PRODID = "-//ProjectPilot//Milestone Plan//EN"
CRLF = "\r\n"
MAX_OCTETS = 75  # RFC 5545 3.1: lines SHOULD NOT be longer than 75 octets, excluding the line break


def escape_text(value: str) -> str:
    """Escape a TEXT value (RFC 5545 3.3.11): backslash, semicolon, comma and newlines."""
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return value.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")


def fold_line(line: str) -> str:
    """Fold a content line at 75 octets without splitting a UTF-8 character (RFC 5545 3.1).

    Continuation lines start with one space, which counts towards their 75 octets.
    """
    parts: list[str] = []
    current, size, limit = "", 0, MAX_OCTETS
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            parts.append(current)
            current, size, limit = "", 0, MAX_OCTETS - 1
        current += char
        size += width
    parts.append(current)
    return (CRLF + " ").join(parts)


def _date(value: date) -> str:
    return value.strftime("%Y%m%d")


def _uid_part(key: str) -> str:
    """A UID-safe form of a milestone key, injective: different keys never share a UID.

    Safe keys are used as they are; any other key (or one starting with the reserved "x-") becomes "x-" plus
    its UTF-8 bytes in hex, which no unencoded key can produce.
    """
    if re.fullmatch(r"[A-Za-z0-9_.-]+", key) and not key.startswith("x-"):
        return key
    return "x-" + key.encode("utf-8").hex()


def _description(milestone: Milestone) -> str:
    lines = []
    if milestone.description:
        lines.append(milestone.description.strip())
    if milestone.deliverables:
        lines.append("Deliverables:\n" + "\n".join(f"- {d}" for d in milestone.deliverables))
    facts = [f"Status: {milestone.status}", f"Due: {milestone.due_date.isoformat()}"]
    if milestone.effort_hours:
        facts.append(f"Effort: {milestone.effort_hours} h")
    if milestone.depends_on:
        facts.append("Depends on: " + ", ".join(milestone.depends_on))
    if milestone.on_critical_path:
        facts.append("On the critical path")
    elif milestone.slack_days:
        facts.append(f"Slack: {milestone.slack_days} days")
    lines.append("\n".join(facts))
    return "\n\n".join(lines)


def build_calendar(project: Project, milestones: Iterable[Milestone], now: datetime | None = None) -> str:
    """Render the plan as an iCalendar document with CRLF line endings.

    Each milestone is an all-day event from its start date through its due date (DTEND is exclusive, so it
    is the day after the due date). UIDs are derived from the project id and milestone key, so re-importing
    an updated plan updates the same events instead of duplicating them.
    """
    stamp = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_text(project.title + ' - plan')}",
    ]
    seen_uids: set[str] = set()
    for m in milestones:
        uid = f"projectpilot-{project.id}-{_uid_part(m.key)}"
        if uid in seen_uids:  # duplicate keys should not happen, but UIDs must stay unique
            uid = f"{uid}-{m.id}"
        seen_uids.add(uid)
        end = max(m.due_date, m.start_date) + timedelta(days=1)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}@projectpilot",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{_date(m.start_date)}",
            f"DTEND;VALUE=DATE:{_date(end)}",
            f"SUMMARY:{escape_text(f'{m.key}: {m.title}')}",
            f"DESCRIPTION:{escape_text(_description(m))}",
        ]
        if m.on_critical_path:
            lines.append("CATEGORIES:Critical path")
        lines += ["STATUS:CONFIRMED", "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return CRLF.join(fold_line(line) for line in lines) + CRLF
