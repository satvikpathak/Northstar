"""Check that the exported files in training/artifacts/<model> (what the backend serves: numpy, int8 word
weights) give the same predictions as the trained PyTorch model, on the whole test split.

Runs the backend's own inference code (backend/app/trained_models/head.py) on the cached test embeddings and
texts, and compares with the run's test_probs.npy (float16 copy of the PyTorch probabilities).

Example:
    python training/verify_export.py --artifacts training/artifacts/task_types \
        --data /data/processed/hf_tasks --emb /data/emb/hf_tasks
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from common import full_report, load_split

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.trained_models.head import TrainedHead  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--artifacts", type=Path, required=True)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--emb", type=Path, required=True)
    args = ap.parse_args()

    head = TrainedHead(args.artifacts)
    codes = [x["code"] for x in head.labels]
    df, x, y = load_split(args.data, args.emb, "test", codes)
    texts = df["text"].tolist()
    t0 = time.perf_counter()
    served = np.concatenate(
        [head.probabilities(x[i : i + 1024], texts[i : i + 1024]) for i in range(0, len(x), 1024)]
    )
    seconds = time.perf_counter() - t0
    trained = np.load(Path(head.config["run_dir"]) / "test_probs.npy").astype(np.float32)
    a = full_report(y, served, head.threshold, codes)
    b = full_report(y, trained, head.threshold, codes)
    keys = ("micro_f1", "macro_f1", "precision_at_1", "precision_at_3")
    result = {
        "test_rows": len(x),
        "max_abs_probability_difference": float(np.abs(served - trained).max()),
        "top1_agreement": float((served.argmax(1) == trained.argmax(1)).mean()),
        "served_metrics": {k: a[k] for k in keys},
        "trained_metrics": {k: b[k] for k in keys},
        "served_ms_per_text": round(1000 * seconds / len(x), 3),
    }
    print(json.dumps(result, indent=1))
    (args.artifacts / "export_check.json").write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
