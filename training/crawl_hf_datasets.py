"""Crawl the public Hugging Face Hub dataset listing (no token) and keep the metadata needed for Model B.

Uses GET https://huggingface.co/api/datasets?full=true&limit=1000 with cursor pagination (Link header),
respects the published rate limit (RateLimit header; 500 requests per 5 minutes) and backs off on 429/5xx.
Writes one JSON object per dataset to a gzip JSONL file; resumable through a cursor checkpoint.

Example:
    python training/crawl_hf_datasets.py --out ~/data/projectpilot/raw/hf_datasets/listing.jsonl.gz
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

API = "https://huggingface.co/api/datasets"
KEEP_CARD_KEYS = (
    "task_categories",
    "task_ids",
    "pretty_name",
    "tags",
    "license",
    "language",
    "size_categories",
)


def _next_link(header: str | None) -> str | None:
    if not header:
        return None
    match = re.search(r"<([^>]+)>;\s*rel=\"next\"", header)
    return match.group(1) if match else None


def _remaining(header: str | None) -> tuple[int | None, int | None]:
    # e.g. "api";r=498;t=262  (r = requests left in window, t = seconds until reset)
    if not header:
        return None, None
    r = re.search(r"r=(\d+)", header)
    t = re.search(r"t=(\d+)", header)
    return (int(r.group(1)) if r else None, int(t.group(1)) if t else None)


def fetch(url: str, max_tries: int = 8) -> tuple[list[dict], str | None, tuple[int | None, int | None]]:
    delay = 5.0
    for attempt in range(1, max_tries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": "projectpilot-training-crawler/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = json.loads(resp.read())
                return body, _next_link(resp.headers.get("Link")), _remaining(resp.headers.get("RateLimit"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429 or exc.code >= 500:
                _, reset = _remaining(exc.headers.get("RateLimit") if exc.headers else None)
                wait = max(delay, float(reset or 0) + 1)
                print(f"HTTP {exc.code}; attempt {attempt}; sleeping {wait:.0f}s", flush=True)
                time.sleep(wait)
                delay = min(delay * 2, 300)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"network error {exc}; attempt {attempt}; sleeping {delay:.0f}s", flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 300)
    raise RuntimeError(f"giving up on {url}")


def slim(item: dict) -> dict:
    card = item.get("cardData") or {}
    return {
        "id": item.get("id"),
        "description": item.get("description") or "",
        "tags": item.get("tags") or [],
        "card": {k: card.get(k) for k in KEEP_CARD_KEYS if k in card},
        "downloads": item.get("downloads"),
        "likes": item.get("likes"),
        "gated": item.get("gated"),
        "createdAt": item.get("createdAt"),
        "lastModified": item.get("lastModified"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--page-size", type=int, default=1000)
    ap.add_argument("--max-pages", type=int, default=0, help="0 = until the listing ends")
    ap.add_argument("--min-sleep", type=float, default=0.7, help="seconds between requests")
    args = ap.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    ckpt = args.out.with_suffix(".cursor.json")
    state = json.loads(ckpt.read_text()) if ckpt.exists() else {}
    url = state.get("next") or f"{API}?full=true&limit={args.page_size}&sort=createdAt&direction=1"
    pages, rows = state.get("pages", 0), state.get("rows", 0)
    started = state.get("started") or datetime.now(UTC).isoformat()
    if state.get("done"):
        print("already complete", state)
        return 0

    with gzip.open(args.out, "at", encoding="utf-8") as fh:
        while url:
            items, nxt, (left, reset) = fetch(url)
            for item in items:
                fh.write(json.dumps(slim(item), ensure_ascii=False) + "\n")
            fh.flush()
            pages += 1
            rows += len(items)
            url = nxt
            ckpt.write_text(json.dumps({"next": url, "pages": pages, "rows": rows, "started": started}))
            if pages % 10 == 0:
                print(
                    f"{datetime.now(UTC).isoformat()} pages={pages} rows={rows} ratelimit_left={left}",
                    flush=True,
                )
            if args.max_pages and pages >= args.max_pages:
                break
            if left is not None and left < 20 and reset:
                time.sleep(reset + 1)
            else:
                time.sleep(args.min_sleep)
    done = url is None
    ckpt.write_text(
        json.dumps(
            {
                "next": url,
                "pages": pages,
                "rows": rows,
                "started": started,
                "done": done,
                "finished": datetime.now(UTC).isoformat(),
            }
        )
    )
    print(f"finished pages={pages} rows={rows} complete={done}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
