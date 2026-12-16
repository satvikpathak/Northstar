"""Prepare the arXiv metadata snapshot for the research-area classifier (Model A).

Steps: read title/abstract/categories from the parquet shards, clean text, drop withdrawn and too-short
records, merge the official arXiv category aliases, drop exact duplicate texts, pick the label set from the
training split only, cap very large primary categories (documented sampling), and write a split by paper id
that is stratified by primary category (deterministic hash order inside each category, so no paper id can
appear in two splits).

Example:
    python training/prepare_arxiv.py --raw ~/data/projectpilot/raw/arxiv \
        --taxonomy ~/data/projectpilot/raw/arxiv_taxonomy/taxonomy.html \
        --out ~/data/projectpilot/processed/arxiv --cap-per-primary 12000 --min-train-support 1500
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

# Official aliases from https://arxiv.org/category_taxonomy ("X is an alias for Y").
ALIASES = {
    "cs.NA": "math.NA",
    "cs.SY": "eess.SY",
    "math.IT": "cs.IT",
    "math.MP": "math-ph",
    "q-fin.EC": "econ.GN",
    "stat.TH": "math.ST",
}
WITHDRAWN = re.compile(
    r"\b(?:this (?:paper|article|manuscript|submission) (?:has been|is) withdrawn|withdrawn by)\b", re.I
)
WS = re.compile(r"\s+")


def parse_taxonomy(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    pairs = re.findall(r"<h4>([^<\s]+)\s*<span>\(([^)]*)\)</span></h4>", text)
    return {code: html.unescape(name) for code, name in pairs}


def stable_hash(value: str, seed: int) -> int:
    return int.from_bytes(hashlib.sha256(f"{seed}:{value}".encode()).digest()[:8], "big")


def clean(text: str | None) -> str:
    return WS.sub(" ", text or "").strip()


def normalise_categories(raw: str) -> list[str]:
    out: list[str] = []
    for cat in (raw or "").split():
        cat = ALIASES.get(cat, cat)
        if cat not in out:
            out.append(cat)
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--taxonomy", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--min-abstract-words", type=int, default=30)
    ap.add_argument("--val-frac", type=float, default=0.05)
    ap.add_argument("--test-frac", type=float, default=0.05)
    ap.add_argument(
        "--cap-per-primary",
        type=int,
        default=12000,
        help="keep at most this many papers per primary category (0 = no cap)",
    )
    ap.add_argument(
        "--min-train-support",
        type=int,
        default=1500,
        help="a category enters the label set if it has this many training papers",
    )
    ap.add_argument("--max-labels", type=int, default=150)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    stats: dict = {"seed": args.seed}

    shards = sorted(args.raw.glob("train-*.parquet"))
    frames = [
        pq.read_table(p, columns=["id", "title", "abstract", "categories", "update_date"]).to_pandas()
        for p in shards
    ]
    df = pd.concat(frames, ignore_index=True)
    del frames
    stats["raw_rows"] = int(len(df))
    stats["raw_shards"] = [
        {"file": p.name, "bytes": p.stat().st_size, "sha256": sha256_file(p)} for p in shards
    ]

    df["title"] = df["title"].map(clean)
    df["abstract"] = df["abstract"].map(clean)
    df = df.drop_duplicates("id")
    stats["after_id_dedupe"] = int(len(df))
    withdrawn = df["abstract"].str.contains(WITHDRAWN)
    df = df[~withdrawn]
    stats["dropped_withdrawn"] = int(withdrawn.sum())
    words = df["abstract"].str.count(" ") + 1
    short = words < args.min_abstract_words
    df = df[~short]
    stats["dropped_short_abstract"] = int(short.sum())

    df["text"] = df["title"] + ". " + df["abstract"]
    key = df["text"].str.lower().str.replace(r"[^a-z0-9]+", "", regex=True)
    dup = key.duplicated(keep="first")
    df = df[~dup].copy()
    stats["dropped_duplicate_text"] = int(dup.sum())

    df["cats"] = df["categories"].map(normalise_categories)
    df = df[df["cats"].map(len) > 0]
    df["primary"] = df["cats"].map(lambda c: c[0])  # first listed category = primary (arXiv listing order)
    df["year"] = pd.to_datetime(df["update_date"]).dt.year.astype("Int64")
    stats["clean_rows"] = int(len(df))
    stats["clean_primary_counts"] = dict(Counter(df["primary"]).most_common())

    # Deterministic per-paper hash: used for sampling and for the stratified split.
    df["h"] = df["id"].map(lambda i: stable_hash(i, args.seed)).astype("uint64")
    df = df.sort_values(["primary", "h"]).reset_index(drop=True)
    if args.cap_per_primary:
        df = df.groupby("primary", sort=False).head(args.cap_per_primary).reset_index(drop=True)
    stats["sampled_rows"] = int(len(df))
    stats["cap_per_primary"] = args.cap_per_primary

    # Stratified split by primary category: rank inside each category in hash order.
    rank = df.groupby("primary", sort=False).cumcount()
    size = df.groupby("primary", sort=False)["id"].transform("size")
    pos = rank / size
    df["split"] = np.where(
        pos < args.test_frac, "test", np.where(pos < args.test_frac + args.val_frac, "val", "train")
    )

    train_counts = Counter(c for cats in df.loc[df["split"] == "train", "cats"] for c in cats)
    labels = [c for c, n in train_counts.most_common() if n >= args.min_train_support][: args.max_labels]
    labels.sort()
    label_set = set(labels)
    df["labels"] = df["cats"].map(lambda cats: [c for c in cats if c in label_set])
    no_label = df["labels"].map(len) == 0
    df = df[~no_label].copy()
    stats["dropped_no_label_in_set"] = int(no_label.sum())
    stats["n_labels"] = len(labels)
    stats["min_train_support"] = args.min_train_support

    taxonomy = parse_taxonomy(args.taxonomy)
    label_info = [
        {
            "code": c,
            "name": taxonomy.get(c, c),
            "archive": c.split(".")[0],
            "train_support": int(train_counts[c]),
        }
        for c in labels
    ]
    (args.out / "labels.json").write_text(json.dumps(label_info, indent=1))

    files = {}
    for split in ("train", "val", "test"):
        part = df[df["split"] == split][["id", "text", "labels", "primary", "cats", "year"]]
        part = part.sample(frac=1.0, random_state=args.seed).reset_index(drop=True)
        path = args.out / f"{split}.parquet"
        part.to_parquet(path, index=False)
        files[split] = {"file": path.name, "rows": int(len(part)), "sha256": sha256_file(path)}
        stats[f"{split}_rows"] = int(len(part))
        stats[f"{split}_labels_per_paper_mean"] = float(part["labels"].map(len).mean())
    stats["files"] = files
    stats["primary_in_label_set_frac_test"] = float(
        df.loc[df["split"] == "test", "primary"].isin(label_set).mean()
    )
    (args.out / "stats.json").write_text(json.dumps(stats, indent=1))
    print(
        json.dumps(
            {k: v for k, v in stats.items() if k not in ("clean_primary_counts", "raw_shards")}, indent=1
        )
    )


if __name__ == "__main__":
    main()
