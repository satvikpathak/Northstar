"""Export real agent runs from a database into app/demo/recordings.json (the demo mode replays).

Usage (from backend/): python scripts/export_recordings.py path/to/runs.db path/to/redactions.json

Only runs that really called a model are exported (cost > 0; the LLM_FAKE script records $0). Text is kept as
the model wrote it, with one disclosed exception: names tied to where the runs were recorded (the course) are
replaced with generic words. redactions.json is a list of [old, new] pairs, applied in order; it is kept out
of the repository, and the export says that replacements were made. User ids and emails are not exported.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "demo" / "recordings.json"

# (old, new) pairs, applied in order to every exported string; read from the file given on the command line.
REDACTIONS: list[tuple[str, str]] = []


def redact(value: object) -> object:
    if isinstance(value, str):
        for old, new in REDACTIONS:
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    return value


def main(db_path: str, redactions_path: str) -> int:
    REDACTIONS[:] = [(old, new) for old, new in json.loads(Path(redactions_path).read_text(encoding="utf-8"))]
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    runs = {}
    for row in con.execute("SELECT * FROM agentrun WHERE cost_usd > 0 ORDER BY id"):
        steps = [
            {
                "id": s["id"],
                "type": s["type"],
                "tool": s["tool"],
                "payload": redact(json.loads(s["payload"] or "{}")),
                "latency_ms": s["latency_ms"],
            }
            for s in con.execute("SELECT * FROM agentstep WHERE run_id = ? ORDER BY idx", (row["id"],))
        ]
        runs[str(row["id"])] = {
            "id": row["id"],
            "agent": row["agent"],
            "parent_run_id": row["parent_run_id"],
            "trigger": row["trigger"],
            "model": row["model"],
            "status": row["status"],
            "task": redact(row["task"] or ""),
            "final_text": redact(row["final_text"] or ""),
            "error": row["error"],
            "input_tokens": row["input_tokens"],
            "output_tokens": row["output_tokens"],
            "cache_read_tokens": row["cache_read_tokens"],
            "cache_write_tokens": row["cache_write_tokens"],
            "cost_usd": row["cost_usd"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "steps": steps,
        }
    project = con.execute(
        "SELECT title, idea FROM project"
        " WHERE id = (SELECT project_id FROM agentrun WHERE cost_usd > 0 LIMIT 1)"
    ).fetchone()
    data = {
        "about": "Real runs of the Northstar agents on Claude, recorded on a sample project.",
        "project": {"title": project["title"], "idea": redact(project["idea"])},
        "redactions_note": (
            "Text is as the model wrote it, except that the name of the course the sample project was "
            "recorded for was replaced with a generic description."
            if REDACTIONS
            else ""
        ),
        "runs": runs,
    }
    text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if "sk-ant" in text:
        raise SystemExit("refusing to write: the export contains something that looks like an API key")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    total = sum(r["cost_usd"] for r in runs.values())
    print(f"wrote {OUT} with {len(runs)} runs, ${total:.4f} of recorded spend")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
