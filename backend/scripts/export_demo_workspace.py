"""Export one real project, with everything the agents made for it, into app/demo/workspace.json.

Usage (from backend/):
    python scripts/export_demo_workspace.py path/to/runs.db path/to/redactions.json [project_id]

The public demo (PUBLIC_DEMO=1) loads this file into a read-only demo workspace. Every row is a real row from
a database where the agents ran on Claude (scope, datasets, papers, plan, review, check-in, chat and the agent
runs with their steps): nothing is written by hand. As in export_recordings.py, names tied to where the runs
were recorded (the course) are replaced with generic words from redactions.json (kept out of the repository).
User ids become "student" or "faculty"; emails, names and password hashes are not exported.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from sqlmodel import Session, SQLModel, col, create_engine, select

from app.agents.schema import upgrade_agent_tables
from app.models import (
    AgentRun,
    AgentStep,
    ChatMessage,
    Checklist,
    DatasetCandidate,
    Milestone,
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

OUT = Path(__file__).resolve().parent.parent / "app" / "demo" / "workspace.json"
# Applied after the redactions file: the course line in the scope agent's task reads as a project fact.
EXTRA = [("Course: deep learning capstone", "Context: capstone project")]
FORBIDDEN = ("NNDL", "viva", "P29", "roll number", "professor", "Shivam", "@uni.test", "sk-ant")
# Columns that hold a user id, by table.
USER_COLUMNS = {
    "project": ["owner_id"],
    "submission": ["created_by"],
    "proposal": ["decided_by"],
    "agentrun": ["user_id"],
}


def redact(value: object, pairs: list[tuple[str, str]]) -> object:
    if isinstance(value, str):
        for old, new in pairs:
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [redact(v, pairs) for v in value]
    if isinstance(value, dict):
        return {k: redact(v, pairs) for k, v in value.items()}
    return value


def main(db_path: str, redactions_path: str, project_id: int = 1) -> int:
    pairs = [(old, new) for old, new in json.loads(Path(redactions_path).read_text(encoding="utf-8"))] + EXTRA
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "runs.db"
        shutil.copy(db_path, copy)  # the schema upgrade below never touches the original
        engine = create_engine(f"sqlite:///{copy}")
        SQLModel.metadata.create_all(engine)
        upgrade_agent_tables(engine)
        with Session(engine) as s:
            roles = {
                u.id: ("faculty" if u.role in (Role.faculty, Role.admin) else "student")
                for u in s.exec(select(User))
            }
            project = s.get(Project, project_id)
            if project is None:
                raise SystemExit(f"no project {project_id}")
            checklist = s.get(Checklist, project.checklist_id) if project.checklist_id else None

            def rows(model, *where):
                return [
                    r.model_dump(mode="json") for r in s.exec(select(model).where(*where).order_by(model.id))
                ]

            runs = rows(AgentRun, col(AgentRun.project_id) == project_id)
            tables = {
                "project": [project.model_dump(mode="json")],
                "scopeversion": rows(ScopeVersion, col(ScopeVersion.project_id) == project_id),
                "datasetcandidate": rows(DatasetCandidate, col(DatasetCandidate.project_id) == project_id),
                "paper": rows(Paper, col(Paper.project_id) == project_id),
                "milestone": rows(Milestone, col(Milestone.project_id) == project_id),
                "submission": rows(Submission, col(Submission.project_id) == project_id),
                "agentrun": runs,
                "agentstep": rows(AgentStep, col(AgentStep.run_id).in_([r["id"] for r in runs])),
                "review": rows(Review, col(Review.project_id) == project_id),
                "proposal": rows(Proposal, col(Proposal.project_id) == project_id),
                "chatmessage": rows(ChatMessage, col(ChatMessage.project_id) == project_id),
                "nudge": rows(Nudge, col(Nudge.project_id) == project_id),
            }
    for table, columns in USER_COLUMNS.items():
        for row in tables[table]:
            for column in columns:
                if row.get(column) is not None:
                    row[column] = roles.get(row[column], "student")
    for row in tables["submission"]:
        row["file_path"] = None  # the uploaded file is not part of the export; its extracted text is
    data = {
        "about": (
            "A real project from a run of the Northstar agents on Claude, loaded as the read-only public "
            "demo. "
            "Every row was written by the app and its agents; nothing was written by hand."
        ),
        "redactions_note": (
            "Text is as the model wrote it, except that a few details of the sample project were made "
            "generic."
        ),
        "checklist_slug": checklist.slug if checklist else None,
        "tables": redact(tables, pairs),
    }
    text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    found = [w for w in FORBIDDEN if re.search(rf"(?i)\b{re.escape(w)}", text)]  # \b: "survival" is fine
    if found:
        raise SystemExit(f"refusing to write: the export still contains {found}")
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT} ({len(text) // 1024} KiB): " + ", ".join(f"{k} {len(v)}" for k, v in tables.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], *(int(a) for a in sys.argv[3:4])))
