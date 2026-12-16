from datetime import UTC, date, datetime
from types import SimpleNamespace

from app.services.ics import build_calendar, escape_text, fold_line


def _unfold(text: str) -> list[str]:
    return text.replace("\r\n ", "").split("\r\n")


def test_escape_text():
    assert escape_text("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"
    assert escape_text("x\r\ny") == "x\\ny"


def test_fold_line_respects_75_octets_and_utf8():
    line = "DESCRIPTION:" + "é" * 100  # 2 octets per char
    folded = fold_line(line)
    physical = folded.split("\r\n")
    assert len(physical) > 1
    assert all(len(p.encode()) <= 75 for p in physical)
    assert all(p.startswith(" ") for p in physical[1:])
    for p in physical:
        p.encode().decode("utf-8")  # no character was split
    assert folded.replace("\r\n ", "") == line
    assert fold_line("SHORT:x") == "SHORT:x"


def test_build_calendar_all_day_events():
    project = SimpleNamespace(id=7, title="Leaf, Doctor; v2")
    milestones = [
        SimpleNamespace(
            id=1,
            key="M1",
            title="Collect data",
            description="Download PlantVillage\nand clean it",
            deliverables=["Clean dataset"],
            depends_on=[],
            effort_hours=12,
            start_date=date(2026, 1, 5),
            due_date=date(2026, 1, 16),
            on_critical_path=True,
            slack_days=0,
            status="done",
        ),
        SimpleNamespace(
            id=2,
            key="M2",
            title="Baseline " + "very long title " * 8,
            description="",
            deliverables=[],
            depends_on=["M1"],
            effort_hours=0,
            start_date=date(2026, 1, 19),
            due_date=date(2026, 1, 19),
            on_critical_path=False,
            slack_days=3,
            status="todo",
        ),
    ]
    text = build_calendar(project, milestones, now=datetime(2026, 1, 1, 12, 0, tzinfo=UTC))
    assert text.endswith("\r\n")
    assert "\n" not in text.replace("\r\n", "")  # only CRLF line breaks
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))

    lines = _unfold(text)
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-2] == "END:VCALENDAR"
    assert "VERSION:2.0" in lines
    assert "X-WR-CALNAME:Leaf\\, Doctor\\; v2 - plan" in lines
    assert lines.count("BEGIN:VEVENT") == 2 and lines.count("END:VEVENT") == 2
    assert "UID:projectpilot-7-M1@projectpilot" in lines
    assert "DTSTAMP:20260101T120000Z" in lines
    assert "DTSTART;VALUE=DATE:20260105" in lines
    assert "DTEND;VALUE=DATE:20260117" in lines  # exclusive end: day after the due date
    assert "DTEND;VALUE=DATE:20260120" in lines  # one-day milestone
    assert "SUMMARY:M1: Collect data" in lines
    assert "CATEGORIES:Critical path" in lines
    description = next(line for line in lines if line.startswith("DESCRIPTION:Download"))
    assert "Download PlantVillage\\nand clean it" in description
    assert "On the critical path" in description
    assert any("Depends on: M1" in line and "Slack: 3 days" in line for line in lines)


def test_uids_are_distinct_and_stable_for_unsafe_keys():
    project = SimpleNamespace(id=1, title="P")

    def ms(mid, key):
        return SimpleNamespace(
            id=mid,
            key=key,
            title=key,
            description="",
            deliverables=[],
            depends_on=[],
            effort_hours=0,
            start_date=date(2026, 1, 1),
            due_date=date(2026, 1, 2),
            on_critical_path=False,
            slack_days=0,
            status="todo",
        )

    keys = ["A/B", "A-B", "x-412f42", "M1"]  # "x-412f42" would collide with the encoded "A/B"
    first = build_calendar(project, [ms(i, k) for i, k in enumerate(keys)])
    replanned = build_calendar(project, [ms(i + 10, k) for i, k in enumerate(keys)])  # new database ids
    uids = [line for line in _unfold(first) if line.startswith("UID:")]
    assert len(set(uids)) == 4
    assert "UID:projectpilot-1-M1@projectpilot" in uids
    assert uids == [line for line in _unfold(replanned) if line.startswith("UID:")]
