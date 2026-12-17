"""Ensemble: average the calibrated probabilities of several trained runs (same model, different seeds).

Each member was trained the same way from a different random start, so their mistakes differ partly, and the
average is usually a little better than any one member. The ensemble is still purely our neural network
(several copies of it); the decision threshold is chosen again on validation for the averaged probabilities.

--val-only prints validation scores and writes nothing (to choose the ensemble size without the test set).

Example:
    python training/ensemble.py --name task_types_ensemble --data /data/processed/hf_tasks \
        --members training/runs/tt_a/<ts> training/runs/tt_b/<ts>
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from common import best_global_threshold, full_report, sigmoid, write_json


def multi_hot(df: pd.DataFrame, codes: list[str]) -> np.ndarray:
    index = {c: i for i, c in enumerate(codes)}
    y = np.zeros((len(df), len(codes)), dtype=np.uint8)
    for r, labels in enumerate(df["labels"]):
        y[r, [index[c] for c in labels]] = 1
    return y


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--members", type=Path, nargs="+", required=True)
    ap.add_argument("--runs", type=Path, default=Path("training/runs"))
    ap.add_argument("--primary-column", default="")
    ap.add_argument("--val-only", action="store_true")
    args = ap.parse_args()

    labels = json.loads((args.data / "labels.json").read_text())
    codes = [x["code"] for x in labels]
    val = pd.read_parquet(args.data / "val.parquet")
    y_va = multi_hot(val, codes)
    p_va = np.mean([sigmoid(np.load(m / "val_logits.npy")) for m in args.members], axis=0)
    threshold, _ = best_global_threshold(y_va, p_va)
    val_report = full_report(y_va, p_va, threshold, codes)
    keys = ("micro_f1", "macro_f1", "precision_at_1", "precision_at_3")
    print("VAL", len(args.members), "members", json.dumps({k: round(val_report[k], 4) for k in keys}))
    if args.val_only:
        return

    test = pd.read_parquet(args.data / "test.parquet")
    p_te = np.mean([sigmoid(np.load(m / "test_logits.npy")) for m in args.members], axis=0)
    index = {c: i for i, c in enumerate(codes)}
    primary = None
    if args.primary_column and args.primary_column in test.columns:
        primary = np.array([index.get(p, -1) for p in test[args.primary_column]], dtype=np.int64)
    report = full_report(multi_hot(test, codes), p_te, threshold, codes, primary)
    report["split"] = "test"
    report["members"] = [m.as_posix() for m in args.members]
    run_dir = args.runs / args.name / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir.mkdir(parents=True, exist_ok=True)
    val_report["split"] = "val"
    write_json(run_dir / "metrics_val.json", val_report)
    write_json(run_dir / "metrics_test.json", report)
    np.save(run_dir / "test_probs.npy", p_te.astype(np.float16))
    print("RUN_DIR", run_dir)
    print("TEST", json.dumps({k: report[k] for k in keys}))


if __name__ == "__main__":
    main()
