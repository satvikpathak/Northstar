"""Baseline: TF-IDF (word 1-2 grams) + one-vs-rest linear model (SGD, logistic loss), no neural network.

Trained on a random subset of the training split (sparse features for millions of abstracts do not fit the
memory budget), threshold chosen on validation, evaluated on the same full test split as the neural head.

Example:
    python training/baseline_tfidf.py --name research_area_tfidf --data ~/data/projectpilot/processed/arxiv \
        --train-subset 300000 --runs training/runs
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.multiclass import OneVsRestClassifier

from common import best_global_threshold, full_report, hardware, write_json


def multi_hot(df: pd.DataFrame, codes: list[str]) -> np.ndarray:
    index = {c: i for i, c in enumerate(codes)}
    y = np.zeros((len(df), len(codes)), dtype=np.uint8)
    for r, labels in enumerate(df["labels"]):
        for c in labels:
            y[r, index[c]] = 1
    return y


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--runs", type=Path, default=Path("training/runs"))
    ap.add_argument("--train-subset", type=int, default=300000, help="0 = full training split")
    ap.add_argument("--max-features", type=int, default=200000)
    ap.add_argument("--alpha", type=float, default=2e-6)
    ap.add_argument("--jobs", type=int, default=16)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--primary-column", default="primary")
    args = ap.parse_args()

    started = datetime.now(UTC)
    run_dir = args.runs / args.name / started.strftime("%Y%m%dT%H%M%SZ")
    run_dir.mkdir(parents=True, exist_ok=True)
    codes = [x["code"] for x in json.loads((args.data / "labels.json").read_text())]
    tr = pd.read_parquet(args.data / "train.parquet")
    if args.train_subset and args.train_subset < len(tr):
        tr = tr.sample(n=args.train_subset, random_state=args.seed)
    va = pd.read_parquet(args.data / "val.parquet")
    te = pd.read_parquet(args.data / "test.parquet")
    config = {
        **{k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
        "model": "TfidfVectorizer(1-2 grams, sublinear_tf) + OneVsRest SGDClassifier(log_loss)",
        "train_rows_used": len(tr),
        "val_rows": len(va),
        "test_rows": len(te),
        "n_labels": len(codes),
        "started_utc": started.isoformat(),
        "hardware": hardware(),
    }
    write_json(run_dir / "config.json", config)

    t0 = time.perf_counter()
    vec = TfidfVectorizer(
        ngram_range=(1, 2),
        max_features=args.max_features,
        sublinear_tf=True,
        min_df=3,
        dtype=np.float32,
        strip_accents="unicode",
    )
    x_tr = vec.fit_transform(tr["text"])
    x_va, x_te = vec.transform(va["text"]), vec.transform(te["text"])
    feat_s = time.perf_counter() - t0
    y_tr, y_va, y_te = multi_hot(tr, codes), multi_hot(va, codes), multi_hot(te, codes)
    keep = y_tr.sum(0) > 0
    clf = OneVsRestClassifier(
        SGDClassifier(loss="log_loss", alpha=args.alpha, max_iter=15, tol=1e-4, random_state=args.seed),
        n_jobs=args.jobs,
    )
    t1 = time.perf_counter()
    clf.fit(x_tr, y_tr[:, keep])
    fit_s = time.perf_counter() - t1

    def probs(x):
        p = np.zeros((x.shape[0], len(codes)), dtype=np.float32)
        p[:, keep] = clf.predict_proba(x)
        return p

    p_va, p_te = probs(x_va), probs(x_te)
    thr, _ = best_global_threshold(y_va, p_va)
    idx = {c: i for i, c in enumerate(codes)}
    prim = (
        np.array([idx.get(p, -1) for p in te[args.primary_column]])
        if args.primary_column in te.columns
        else None
    )
    rep = full_report(y_te, p_te, thr, codes, prim)
    rep.update(
        {
            "split": "test",
            "feature_seconds": round(feat_s, 1),
            "fit_seconds": round(fit_s, 1),
            "vocabulary_size": len(vec.vocabulary_),
        }
    )
    write_json(run_dir / "metrics_test.json", rep)
    val = full_report(y_va, p_va, thr, codes)
    val["split"] = "val"
    write_json(run_dir / "metrics_val.json", val)  # lets model choices be compared with the baseline on val
    np.save(run_dir / "test_probs.npy", p_te.astype(np.float16))  # for evaluate.py; not committed
    np.save(run_dir / "val_probs.npy", p_va.astype(np.float16))
    with (run_dir / "train_log.jsonl").open("w") as fh:
        fh.write(
            json.dumps(
                {
                    "stage": "fit",
                    "feature_seconds": feat_s,
                    "fit_seconds": fit_s,
                    "ts_utc": datetime.now(UTC).isoformat(),
                }
            )
            + "\n"
        )
    print("RUN_DIR", run_dir)
    print("TEST", json.dumps({k: rep[k] for k in ("micro_f1", "macro_f1", "precision_at_1")}))


if __name__ == "__main__":
    main()
