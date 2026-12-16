"""Write data_manifest.json into a run directory: data sources, licences, row counts, split sizes and the
sha256 of every processed split file (copied from the prepare step's stats.json and re-checked here).

Example:
    python training/write_manifest.py --run-dir training/runs/research_area/<ts> --source arxiv \
        --data /data/processed/arxiv
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import sha256_file, write_json

SOURCES = {
    "arxiv": {
        "name": "arXiv metadata snapshot (Cornell University / arXiv), Hugging Face mirror",
        "url": "https://huggingface.co/datasets/librarian-bots/arxiv-metadata-snapshot",
        "original": "https://www.kaggle.com/datasets/Cornell-University/arxiv",
        "licence": "CC0-1.0 (dataset card: license: cc0-1.0)",
        "fields_used": ["id", "title", "abstract", "categories", "update_date"],
        "extra": {"taxonomy": "https://arxiv.org/category_taxonomy (category names and aliases)"},
    },
    "hf_tasks": {
        "name": "Hugging Face Hub public dataset listing (metadata only)",
        "url": "https://huggingface.co/api/datasets?full=true",
        "original": "https://huggingface.co/docs/hub/api",
        "licence": "Hub metadata used under the Hugging Face terms of service; each card keeps its own "
        "licence. We use only the listing fields (id, card excerpt, task tags), not dataset contents.",
        "fields_used": ["id", "description (card excerpt)", "cardData.pretty_name", "tags: task_categories"],
        "extra": {},
    },
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--source", choices=sorted(SOURCES), required=True)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--raw-info", type=Path, default=None, help="optional JSON with download facts")
    args = ap.parse_args()
    stats = json.loads((args.data / "stats.json").read_text())
    files = {}
    for split, info in stats["files"].items():
        actual = sha256_file(args.data / info["file"])
        files[split] = {**info, "sha256_verified": actual == info["sha256"]}
    manifest = {
        "source": SOURCES[args.source],
        "download": json.loads(args.raw_info.read_text()) if args.raw_info else None,
        "processing": {
            k: v for k, v in stats.items() if k not in ("files", "clean_primary_counts", "label_counts_all")
        },
        "splits": files,
        "labels_file_sha256": sha256_file(args.data / "labels.json"),
    }
    write_json(args.run_dir / "data_manifest.json", manifest)
    print(json.dumps({s: (f["rows"], f["sha256_verified"]) for s, f in files.items()}))


if __name__ == "__main__":
    main()
