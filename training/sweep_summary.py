"""Collect the validation scores of a hyperparameter sweep into one JSON file (read by write_model_card.py).

Only validation numbers are used to pick the winner; test numbers are not read here.

Example:
    python training/sweep_summary.py --out training/runs/task_types_sweep_summary.json \
        --final training/runs/task_types/<ts> --names task_types_sweep_base tt_wd_a tt_wd_b
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

NOTES = {"word_dim": "learned word vectors fed to the MLP (tried, lost on validation, code removed)"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--final", type=Path, required=True, help="the final run, re-run with the chosen config")
    ap.add_argument("--names", nargs="+", required=True, help="run names (or name/<ts>) under training/runs")
    ap.add_argument("--runs", type=Path, default=Path("training/runs"))
    ap.add_argument("--seed-checks", nargs="*", default=[], help="other seeds of the chosen settings")
    args = ap.parse_args()
    rows = []
    for name in args.names + args.seed_checks:
        folder = args.runs / name  # a run name (all its runs) or one run folder such as research_area/<ts>
        for run in [folder] if (folder / "config.json").exists() else sorted(folder.iterdir()):
            cfg = json.loads((run / "config.json").read_text())
            stopped = not (run / "metrics_val.json").exists()
            # stopped by hand before it finished: best epoch of its log (threshold tuned per epoch)
            if stopped:
                log = [json.loads(x) for x in (run / "train_log.jsonl").read_text().splitlines()]
                best_epoch = max(log, key=lambda r: r["val_micro_f1"])
                val = {k: best_epoch["val_" + k] for k in ("micro_f1", "macro_f1", "precision_at_1")}
            else:
                val = json.loads((run / "metrics_val.json").read_text())
            words = "TF-IDF wide part" if cfg.get("tfidf_dir") else "no"
            if cfg.get("word_dim"):
                words += f" + {NOTES['word_dim']}, word_dim {cfg['word_dim']}"
            rows.append(
                {
                    "run": run.as_posix(),
                    "words": words,
                    **{k: cfg[k] for k in ("hidden_sizes", "dropout", "weight_decay", "learning_rate")},
                    "pos_weight_cap": cfg["pos_weight_cap"],
                    "wide_learning_rate": cfg.get("wide_learning_rate") if cfg.get("tfidf_dir") else None,
                    "seed": cfg["seed"],
                    "role": "seed check"
                    if name in args.seed_checks
                    else ("stopped early by hand" if stopped else "candidate"),
                    "epochs_logged": sum(1 for _ in (run / "train_log.jsonl").open()),
                    "val_micro_f1": val["micro_f1"],
                    "val_macro_f1": val["macro_f1"],
                    "val_precision_at_1": val["precision_at_1"],
                }
            )
    best = max((r for r in rows if r["role"] == "candidate"), key=lambda r: r["val_micro_f1"])
    final_val = json.loads((args.final / "metrics_val.json").read_text())["micro_f1"]
    summary = {
        "selection": "highest validation micro-F1; test metrics were not used",
        "chosen": f"{best['run']} (re-run as {args.final.as_posix()} with the same settings; validation "
        f"micro-F1 {best['val_micro_f1']:.4f} -> {final_val:.4f})",
        "runs": rows,
    }
    args.out.write_text(json.dumps(summary, indent=1))
    print(summary["chosen"])
    for r in rows:
        print(f"{r['run']:<55} {r['words'][:16]:<17} {r['val_micro_f1']:.4f} {r['val_precision_at_1']:.4f}")


if __name__ == "__main__":
    main()
