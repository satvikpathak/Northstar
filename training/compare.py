"""Is our model really better than each baseline? A paired bootstrap over the test samples.

We draw the test samples with replacement (same draw for every model), recompute each metric for our model
and for the baseline on that draw, and keep the difference. After 1,000 draws, the middle 95% of the
differences is the 95% confidence interval. If the whole interval is above zero, the win is not an accident
of which samples happened to land in the test split.

Metrics: micro-F1 and macro-F1 (each model at its own threshold chosen on validation; the top label always
counts as predicted), precision@1 and precision@3 (from the probability ranking alone).

Example:
    python training/compare.py --data /data/processed/arxiv --ours training/runs/research_area/<ts> \
        --baseline "TF-IDF + linear=training/runs/research_area_tfidf_full/<ts>" --out comparison_ci.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from common import predict_with_threshold, write_json


def load_run(run: Path) -> tuple[np.ndarray, float]:
    metrics = json.loads((run / "metrics_test.json").read_text())
    return np.load(run / "test_probs.npy").astype(np.float32), metrics["threshold"]


def per_sample_counts(y: np.ndarray, probs: np.ndarray, threshold: float) -> dict[str, np.ndarray]:
    """Everything the metrics need, per test sample, so a bootstrap draw only has to add rows up."""
    pred = predict_with_threshold(probs, threshold)
    top3 = np.argsort(-probs, axis=1)[:, :3]
    return {
        "tp": (pred & y).astype(np.int32),  # per sample and label
        "fp": (pred & (1 - y)).astype(np.int32),
        "fn": ((1 - pred) & y).astype(np.int32),
        "hit1": y[np.arange(len(y)), top3[:, 0]].astype(np.float64),
        "hit3": np.take_along_axis(y, top3, axis=1).sum(1) / 3.0,
    }


def metrics_from(c: dict[str, np.ndarray], rows: np.ndarray) -> dict[str, float]:
    tp, fp, fn = c["tp"][rows].sum(0), c["fp"][rows].sum(0), c["fn"][rows].sum(0)
    micro = 2 * tp.sum() / max(2 * tp.sum() + fp.sum() + fn.sum(), 1)
    present = (tp + fn) > 0
    per_label = np.divide(2 * tp, 2 * tp + fp + fn, out=np.zeros(len(tp)), where=(2 * tp + fp + fn) > 0)
    return {
        "micro_f1": float(micro),
        "macro_f1": float(per_label[present].mean()),
        "precision_at_1": float(c["hit1"][rows].mean()),
        "precision_at_3": float(c["hit3"][rows].mean()),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--ours", type=Path, required=True)
    ap.add_argument("--ours-name", default="ours")
    ap.add_argument("--baseline", nargs="+", required=True, help='"Name=run_dir" entries')
    ap.add_argument("--draws", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    codes = [x["code"] for x in json.loads((args.data / "labels.json").read_text())]
    index = {c: i for i, c in enumerate(codes)}
    test = pd.read_parquet(args.data / "test.parquet", columns=["labels"])
    y = np.zeros((len(test), len(codes)), dtype=np.uint8)
    for r, labels in enumerate(test["labels"]):
        y[r, [index[c] for c in labels]] = 1

    ours = per_sample_counts(y, *load_run(args.ours))
    everything = np.arange(len(y))
    result = {
        "ours": args.ours.as_posix(),
        "draws": args.draws,
        "seed": args.seed,
        "n_test": len(y),
        "ours_metrics": metrics_from(ours, everything),
        "baselines": [],
    }
    rng = np.random.default_rng(args.seed)
    draws = [rng.integers(0, len(y), len(y)) for _ in range(args.draws)]
    for item in args.baseline:
        name, run = item.split("=", 1)
        base = per_sample_counts(y, *load_run(Path(run)))
        diffs = {k: [] for k in result["ours_metrics"]}
        for rows in draws:
            a, b = metrics_from(ours, rows), metrics_from(base, rows)
            for k in diffs:
                diffs[k].append(a[k] - b[k])
        base_metrics = metrics_from(base, everything)
        entry = {"name": name, "run": run, "metrics": base_metrics, "difference": {}}
        for k, d in diffs.items():
            lo, hi = np.percentile(d, [2.5, 97.5])
            entry["difference"][k] = {
                "ours_minus_baseline": result["ours_metrics"][k] - base_metrics[k],
                "ci95": [float(lo), float(hi)],
                "ci_excludes_zero": bool(lo > 0 or hi < 0),
            }
            print(
                f"{name:<40} {k:<15} {entry['difference'][k]['ours_minus_baseline']:+.4f} "
                f"95% CI [{lo:+.4f}, {hi:+.4f}]"
            )
        result["baselines"].append(entry)
    write_json(args.out, result)


if __name__ == "__main__":
    main()
