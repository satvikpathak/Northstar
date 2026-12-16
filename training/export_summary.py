"""Export a finished run into training/artifacts/<model>/ for the app: the weights (model.safetensors,
model.onnx), head.json (labels, threshold, temperature, run_dir) and a compact summary.json with the training
curves and test metrics for the "Models we trained" page. Everything is copied from the run's own files.

Example:
    python training/export_summary.py --run-dir training/runs/research_area/<ts> \
        --out-dir training/artifacts/research_area --title "Research-area classifier"
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--notebook", default="")
    args = ap.parse_args()
    run = args.run_dir
    cfg = json.loads((run / "config.json").read_text())
    test = json.loads((run / "metrics_test.json").read_text())
    manifest = json.loads((run / "data_manifest.json").read_text())
    comparison = json.loads((run / "comparison.json").read_text())
    log = [json.loads(line) for line in (run / "train_log.jsonl").read_text().splitlines() if line.strip()]
    per = sorted(test["per_label"], key=lambda r: r["f1"], reverse=True)
    summary = {
        "title": args.title,
        "run_dir": run.as_posix(),
        "model_card": (run / "MODEL_CARD.md").as_posix(),
        "notebook": args.notebook,
        "data_source": manifest["source"]["url"],
        "data_licence": manifest["source"]["licence"],
        "rows": {split: manifest["splits"][split]["rows"] for split in ("train", "val", "test")},
        "num_labels": cfg["num_labels"],
        "architecture": {
            "encoder": cfg["embedding_model"],
            "hidden_sizes": cfg["hidden_sizes"],
            "dropout": cfg["dropout"],
            "num_parameters": cfg["num_parameters"],
            "loss": cfg["loss"],
            "optimiser": cfg["optimiser"],
        },
        "hardware": cfg["hardware"].get("cpu_model", cfg["hardware"].get("machine")),
        "train_wall_seconds": test["train_wall_seconds"],
        "best_epoch": test["best_epoch"],
        "curves": [
            {
                k: round(r[k], 5) if isinstance(r[k], float) else r[k]
                for k in (
                    "epoch",
                    "train_loss",
                    "val_loss",
                    "val_micro_f1",
                    "val_macro_f1",
                    "val_precision_at_1",
                )
            }
            for r in log
        ],
        "test": {
            k: test.get(k)
            for k in (
                "micro_f1",
                "macro_f1",
                "precision_at_1",
                "precision_at_3",
                "primary_top1_accuracy",
                "primary_top3_accuracy",
                "ece_raw",
                "ece_temperature_scaled",
                "threshold",
                "n_samples",
            )
        },
        "comparison": comparison,
        "best_labels": per[:8],
        "worst_labels": per[-8:][::-1],
    }
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    for name in ("model.safetensors", "model.onnx"):
        shutil.copyfile(run / name, out / name)
    head = json.loads((run / "head.json").read_text())
    head["run_dir"] = run.as_posix()
    (out / "head.json").write_text(json.dumps(head, indent=1))
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(f"exported {run} -> {out}: {sorted(f.name for f in out.iterdir())}")


if __name__ == "__main__":
    main()
