"""Build the TF-IDF word features that the wide part of the wide & deep model reads (see model.py).

A TF-IDF vector has one entry per vocabulary term (single words and two-word phrases). The entry is
(1 + log of the term count in the text) x (inverse document frequency of the term), and the vector is scaled
to length 1. Rare, specific terms ("tokamak", "lerobot") get high weights; common words get low ones.

The vocabulary and the IDF weights are learned from the TRAINING split only, then applied unchanged to the
validation and test splits. Settings match the TF-IDF baseline (baseline_tfidf.py), so the wide part sees
exactly the information the linear baseline sees.

Outputs in --out: vocabulary.json (terms in column order), idf.npy, settings.json, and
{train,val,test}.npz (scipy sparse CSR matrices, one row per sample, same row order as the parquet files).

Example:
    python training/tfidf_features.py --data /data/processed/arxiv --out /data/tfidf/arxiv
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer

SETTINGS = {
    "lowercase": True,
    "strip_accents": "unicode",
    "token_pattern": r"(?u)\b\w\w+\b",
    "ngram_range": [1, 2],
    "min_df": 3,
    "sublinear_tf": True,
    "norm": "l2",
    "smooth_idf": True,
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-features", type=int, default=200000)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    vec = TfidfVectorizer(
        lowercase=SETTINGS["lowercase"],
        strip_accents=SETTINGS["strip_accents"],
        token_pattern=SETTINGS["token_pattern"],
        ngram_range=tuple(SETTINGS["ngram_range"]),
        min_df=SETTINGS["min_df"],
        sublinear_tf=SETTINGS["sublinear_tf"],
        norm=SETTINGS["norm"],
        smooth_idf=SETTINGS["smooth_idf"],
        max_features=args.max_features,
        dtype=np.float32,
    )
    train_text = pd.read_parquet(args.data / "train.parquet", columns=["text"])["text"]
    x = vec.fit_transform(train_text)
    sp.save_npz(args.out / "train.npz", x.tocsr())
    print(f"train: {x.shape}, {x.nnz:,} non-zeros, {time.perf_counter() - t0:.0f}s", flush=True)
    for split in ("val", "test"):
        text = pd.read_parquet(args.data / f"{split}.parquet", columns=["text"])["text"]
        sp.save_npz(args.out / f"{split}.npz", vec.transform(text).tocsr())
    terms = [""] * len(vec.vocabulary_)
    for term, column in vec.vocabulary_.items():
        terms[column] = term
    (args.out / "vocabulary.json").write_text(json.dumps(terms, ensure_ascii=False))
    np.save(args.out / "idf.npy", vec.idf_.astype(np.float32))
    settings = {
        **SETTINGS,
        "max_features": args.max_features,
        "vocabulary_size": len(terms),
        "fitted_on": str(args.data / "train.parquet"),
        "seconds": round(time.perf_counter() - t0, 1),
    }
    (args.out / "settings.json").write_text(json.dumps(settings, indent=1))
    print(json.dumps(settings))


if __name__ == "__main__":
    main()
