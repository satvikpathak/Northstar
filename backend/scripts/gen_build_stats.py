"""Write app/build_stats.json: the number of backend tests, counted by pytest itself.

Run from backend/: python scripts/gen_build_stats.py, and commit the file. CI runs it with --check, which
fails when the committed count no longer matches the suite, so the number on the landing page
(GET /api/public/stats) is always the real one for the code being built.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "build_stats.json"


def main() -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT, capture_output=True, text=True
    )
    match = re.search(r"^(\d+) tests? collected", proc.stdout, re.M)
    if proc.returncode != 0 or not match:
        sys.stderr.write(proc.stdout[-2000:] + proc.stderr[-2000:])
        return 1
    tests = int(match.group(1))
    if "--check" in sys.argv:
        try:
            committed = json.loads(OUT.read_text(encoding="utf-8")).get("tests")
        except (OSError, ValueError):
            committed = None
        if committed != tests:
            sys.stderr.write(
                f"{OUT.name} says {committed} tests, pytest collects {tests}: "
                "run scripts/gen_build_stats.py\n"
            )
            return 1
        print(f"{OUT.name}: {tests} tests, up to date")
        return 0
    data = {"tests": tests, "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat()}
    OUT.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {data}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
