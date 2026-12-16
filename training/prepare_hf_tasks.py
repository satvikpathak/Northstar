"""Prepare Hugging Face Hub dataset metadata for the task-type predictor (Model B).

Input: the gzip JSONL written by crawl_hf_datasets.py. Keeps datasets that declare `task_categories` and
have a card description. Text = readable repo name + pretty name + card description (the listing's card
excerpt, with the "See the full description" suffix removed). Labels = declared task categories with enough
training support ("other" dropped).

Leakage control: many authors upload near-identical templated cards (e.g. hundreds of LeRobot recordings),
and different authors reuse the same card text. Near-duplicate card templates (digits stripped, first 400
chars) are capped per template, the split is by author (no author in two splits), and any validation or test
card whose template already occurs in an earlier split is dropped. Authors are also capped so a single
uploader cannot dominate the training data.

Example:
    python training/prepare_hf_tasks.py --listing ~/data/projectpilot/raw/hf_datasets/listing.jsonl.gz \
        --out ~/data/projectpilot/processed/hf_tasks
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

SUFFIX = re.compile(r"\s*(?:…|\.\.\.)?\s*See the full description on the dataset page:\s*\S+\s*$")
WS = re.compile(r"\s+")
DIGITS = re.compile(r"\d+")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def stable_hash(value: str, seed: int) -> int:
    return int.from_bytes(hashlib.sha256(f"{seed}:{value}".encode()).digest()[:8], "big")


def readable_name(repo_id: str) -> str:
    name = repo_id.split("/", 1)[-1]
    return WS.sub(" ", re.sub(r"[-_.]+", " ", name)).strip()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--listing", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--min-desc-chars", type=int, default=80)
    ap.add_argument("--max-per-template", type=int, default=20)
    ap.add_argument("--max-per-author", type=int, default=300)
    ap.add_argument("--min-train-support", type=int, default=100)
    ap.add_argument("--val-frac", type=float, default=0.1)
    ap.add_argument("--test-frac", type=float, default=0.1)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    stats: dict = {"seed": args.seed, "listing_sha256": sha256_file(args.listing)}

    rows, n_listed = [], 0
    with gzip.open(args.listing, "rt", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            n_listed += 1
            cats = sorted({t.split(":", 1)[1] for t in d.get("tags", []) if t.startswith("task_categories:")})
            if not cats:
                continue
            desc = WS.sub(" ", SUFFIX.sub("", d.get("description") or "")).strip()
            pretty = (d.get("card") or {}).get("pretty_name") or ""
            if not isinstance(pretty, str):
                pretty = ""
            rows.append(
                {
                    "id": d["id"],
                    "author": d["id"].split("/", 1)[0] if "/" in d["id"] else d["id"],
                    "desc": desc,
                    "pretty": WS.sub(" ", pretty).strip(),
                    "cats": cats,
                    "downloads": d.get("downloads") or 0,
                    "likes": d.get("likes") or 0,
                }
            )
    df = pd.DataFrame(rows).drop_duplicates("id")
    stats["listed_datasets"] = n_listed
    stats["with_task_categories"] = int(len(df))
    short = df["desc"].str.len() < args.min_desc_chars
    df = df[~short].copy()
    stats["dropped_short_description"] = int(short.sum())

    df["h"] = df["id"].map(lambda i: stable_hash(i, args.seed)).astype("uint64")
    df["template"] = df["desc"].str.lower().str.replace(DIGITS, "#", regex=True).str[:400]
    df = df.sort_values(["downloads", "h"], ascending=[False, True])  # keep the most-used copy first
    before = len(df)
    df = df.groupby("template", sort=False).head(args.max_per_template)
    stats["dropped_template_duplicates"] = int(before - len(df))
    before = len(df)
    df = df.groupby("author", sort=False).head(args.max_per_author)
    stats["dropped_author_cap"] = int(before - len(df))

    parts = [readable_name(i) for i in df["id"]]
    df["text"] = [
        ". ".join(x for x in (name, pretty if pretty.lower() != name.lower() else "", desc) if x)
        for name, pretty, desc in zip(parts, df["pretty"], df["desc"], strict=True)
    ]

    # Split by author namespace: no author appears in two splits.
    authors = pd.Series(df["author"].unique())
    ah = authors.map(lambda a: stable_hash("author:" + a, args.seed) / 2**64)
    split_of = dict(
        zip(
            authors,
            np.where(
                ah < args.test_frac, "test", np.where(ah < args.test_frac + args.val_frac, "val", "train")
            ),
            strict=True,
        )
    )
    df["split"] = df["author"].map(split_of)
    # Different authors reuse the same card text (e.g. LeRobot's generated cards). A validation or test card
    # whose template also occurs in an earlier split would be a near-copy of a seen example, so drop it.
    seen = set(df.loc[df["split"] == "train", "template"])
    leak_val = (df["split"] == "val") & df["template"].isin(seen)
    seen |= set(df.loc[(df["split"] == "val") & ~leak_val, "template"])
    leak_test = (df["split"] == "test") & df["template"].isin(seen)
    stats["dropped_val_template_seen_in_train"] = int(leak_val.sum())
    stats["dropped_test_template_seen_in_train_or_val"] = int(leak_test.sum())
    df = df[~(leak_val | leak_test)].copy()

    train_counts = Counter(c for cats in df.loc[df["split"] == "train", "cats"] for c in cats)
    labels = sorted(c for c, n in train_counts.items() if n >= args.min_train_support and c != "other")
    label_set = set(labels)
    df["labels"] = df["cats"].map(lambda cats: [c for c in cats if c in label_set])
    none = df["labels"].map(len) == 0
    df = df[~none].copy()
    stats["dropped_no_label_in_set"] = int(none.sum())
    stats["n_labels"] = len(labels)
    stats["min_train_support"] = args.min_train_support
    (args.out / "labels.json").write_text(
        json.dumps(
            [{"code": c, "name": c.replace("-", " "), "train_support": int(train_counts[c])} for c in labels],
            indent=1,
        )
    )

    files = {}
    for split in ("train", "val", "test"):
        part = df[df["split"] == split][["id", "author", "text", "labels", "cats", "downloads", "likes"]]
        part = part.sample(frac=1.0, random_state=args.seed).reset_index(drop=True)
        path = args.out / f"{split}.parquet"
        part.to_parquet(path, index=False)
        files[split] = {
            "file": path.name,
            "rows": int(len(part)),
            "authors": int(part["author"].nunique()),
            "sha256": sha256_file(path),
        }
        stats[f"{split}_rows"] = int(len(part))
        stats[f"{split}_labels_per_dataset_mean"] = float(part["labels"].map(len).mean())
    stats["files"] = files
    stats["label_counts_all"] = dict(Counter(c for cats in df["labels"] for c in cats).most_common())
    (args.out / "stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps({k: v for k, v in stats.items() if k != "label_counts_all"}, indent=1))


if __name__ == "__main__":
    main()
