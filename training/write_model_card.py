"""Write MODEL_CARD.md for a run. Every number comes from the run's own files (config.json, metrics_test.json,
data_manifest.json, comparison.json, comparison_ci.json, head.json), so the card cannot drift from what was
measured.

Example:
    python training/write_model_card.py --run-dir training/runs/research_area/<ts> --kind research_area
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

TEXT = {
    "research_area": {
        "title": "Model A - research-area classifier (arXiv categories)",
        "use": "Suggest the research area of a student project idea or abstract as arXiv subject categories, "
        "shown to the student and used by ProjectPilot's scope agent to name the area. Advisory only.",
        "input": "Title and abstract of a paper (training); title plus idea text of a project (use).",
        "limits": [
            "Trained on arXiv papers: areas that rarely appear on arXiv (e.g. most humanities, business, "
            "clinical practice) are not covered and will be mapped to the nearest arXiv category.",
            "Large primary categories were capped at 12,000 papers each, so the test distribution is more "
            "balanced than arXiv itself; metrics on the natural distribution may differ.",
            "Labels are the categories authors chose to list; cross-listing is inconsistent, so some "
            "'false positives' are plausible categories the authors did not list.",
            "Short project ideas are shorter than abstracts; predictions on one-sentence ideas are less "
            "certain.",
            "English only (the embedding model is English).",
        ],
    },
    "task_types": {
        "title": "Model B - dataset task-type predictor (Hugging Face task categories)",
        "use": "Predict which Hugging Face task categories a project needs, so ProjectPilot's dataset "
        "scout can search the Hub with the right task filters and rank candidate datasets by task match. "
        "Advisory only.",
        "input": "Repository name, pretty name and card excerpt of a Hub dataset (training); "
        "project text (use).",
        "limits": [
            "Labels are the task categories uploaders declared; many cards declare too few or loosely chosen "
            "tasks, which caps the reachable scores.",
            "Trained on dataset descriptions, used on project descriptions: a domain shift.",
            "Rare tasks (around 100-300 training datasets) score far lower than common ones; see the "
            "per-label table.",
            "The split is by author, so scores reflect new uploaders. Near-duplicate templated cards were "
            "capped, and validation/test cards whose template also occurs in an earlier split were dropped.",
        ],
    },
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--kind", choices=sorted(TEXT), required=True)
    ap.add_argument("--artifacts", type=Path, required=True, help="folder with the committed weights")
    ap.add_argument("--sweep", type=Path, default=None, help="optional sweep summary JSON")
    args = ap.parse_args()
    run, t = args.run_dir, TEXT[args.kind]
    cfg = json.loads((run / "config.json").read_text())
    m = json.loads((run / "metrics_test.json").read_text())
    man = json.loads((run / "data_manifest.json").read_text())
    comp = json.loads((run / "comparison.json").read_text())
    head = json.loads((args.artifacts / "head.json").read_text())
    hw = cfg["hardware"]

    lines = [f"# {t['title']}", "", f"Run: `{run.as_posix()}`", "", "## Intended use", "", t["use"], ""]
    lines += ["Not for grading, admission or any decision about a person.", ""]
    lines += ["## Model", ""]
    lines += [
        f"- Input encoder (frozen, not trained by us): `{cfg['embedding_model']}` (MIT licence), "
        f"{cfg['embedding_dim']}-d L2-normalised sentence embeddings via fastembed ONNX.",
        f"- Deep part (ours): MLP {cfg['embedding_dim']} -> "
        + " -> ".join(str(h) for h in cfg["hidden_sizes"])
        + f" -> {cfg['num_labels']} (Linear, LayerNorm, GELU, dropout {cfg['dropout']}) "
        "(`training/model.py`).",
    ]
    if "wide" in head:
        st = head["wide"]["settings"]
        lines += [
            f"- Wide part (ours): one linear layer on the TF-IDF vector of the same text (word 1-2 grams, "
            f"{head['wide']['vocabulary_size']:,} terms, vocabulary and IDF fitted on the training split "
            f"only, sublinear tf, l2 norm, min_df {st['min_df']}; `training/tfidf_features.py`). "
            "Its logits are added to the MLP's and both parts are trained together (`WideDeepClassifier`). "
            f"Word weights use SparseAdam, lr {cfg['wide_learning_rate']}.",
            f"- Served copy: the word weights are stored as int8 with one scale per term (largest rounding "
            f"error {head['wide']['int8_max_abs_error']:.2g}); see `export_check.json` for the served "
            "model's test scores.",
        ]
    lines += [
        f"- {cfg['num_parameters']:,} trained parameters in total.",
        f"- Loss: {cfg['loss']}"
        + (
            f" (pos_weight = sqrt(neg/pos), range {cfg['pos_weight_range']}). "
            if cfg["pos_weight_range"]
            else " (no class weighting). "
        )
        + f"Optimiser: {cfg['optimiser']}, lr {cfg['learning_rate']}, weight decay {cfg['weight_decay']}, "
        f"batch {cfg['batch_size']}, {cfg['schedule']}, early stopping (patience {cfg['patience']}) on "
        "validation micro-F1.",
        f"- Best epoch {m['best_epoch']} of {m['epochs_run']} run; training wall time "
        f"{m['train_wall_seconds'] / 60:.1f} min on {hw.get('cpu_model', hw['machine'])} "
        f"(CPU only, {cfg['threads']} threads, torch {hw.get('torch')}).",
        f"- Decision threshold {head['threshold']} and temperature {head['temperature']:.3f}, both chosen on "
        "validation; at least the top-1 label is always returned.",
        "",
    ]
    src = man["source"]
    lines += ["## Data", ""]
    lines += [
        f"- Source: {src['name']} - {src['url']}",
        f"- Licence: {src['licence']}",
        f"- Fields used: {', '.join(src['fields_used'])}",
    ]
    for split in ("train", "val", "test"):
        s = man["splits"][split]
        lines.append(f"- {split}: {s['rows']:,} rows, sha256 `{s['sha256']}`")
    lines += ["- Processing and split details: `data_manifest.json` in the run folder.", ""]
    lines += [
        "## Test results",
        "",
        f"Held-out test split, {m['n_samples']:,} samples, {m['n_labels']} labels.",
        "",
    ]
    keys = [
        ("micro_f1", "micro-F1"),
        ("macro_f1", "macro-F1"),
        ("precision_at_1", "precision@1"),
        ("precision_at_3", "precision@3"),
        ("primary_top1_accuracy", "primary top-1 accuracy"),
        ("primary_top3_accuracy", "primary top-3 accuracy"),
    ]
    keys = [(k, n) for k, n in keys if comp[0].get(k) is not None]
    lines.append("| model | " + " | ".join(n for _, n in keys) + " |")
    lines.append("|---|" + "---|" * len(keys))
    for row in comp:
        lines.append(f"| {row['model']} | " + " | ".join(f"{row[k]:.4f}" for k, _ in keys) + " |")
    ours = comp[0]
    for row in comp[1:]:
        for k, n in keys:
            if row[k] > ours[k]:
                lines += [
                    "",
                    f"Note: the baseline '{row['model']}' scores higher than our model on {n} "
                    f"({row[k]:.4f} vs {ours[k]:.4f}).",
                ]
    ci_path = run / "comparison_ci.json"
    if ci_path.exists():
        ci = json.loads(ci_path.read_text())
        lines += [
            "",
            f"Paired bootstrap over the test samples ({ci['draws']} draws): our model minus each baseline, "
            "with the 95% confidence interval (`comparison_ci.json`, `training/compare.py`).",
            "",
            "| baseline | micro-F1 | macro-F1 | precision@1 | precision@3 |",
            "|---|---|---|---|---|",
        ]
        for b in ci["baselines"]:
            cells = []
            for k in ("micro_f1", "macro_f1", "precision_at_1", "precision_at_3"):
                d = b["difference"][k]
                cells.append(f"{d['ours_minus_baseline']:+.4f} [{d['ci95'][0]:+.4f}, {d['ci95'][1]:+.4f}]")
            lines.append(f"| {b['name']} | " + " | ".join(cells) + " |")
    if args.sweep:
        sweep = json.loads(args.sweep.read_text())
        lines += ["", f"Hyperparameters were chosen by a small sweep ({sweep['selection']}):", ""]
        lines += [
            "| run | word features | hidden | dropout | weight decay | lr | word lr | pos_weight cap | "
            "val micro-F1 | val P@1 |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in sweep["runs"]:
            lines.append(
                f"| `{r['run']}` | {r.get('words', 'no')} | {r['hidden_sizes']} | {r['dropout']} | "
                f"{r['weight_decay']} | {r['learning_rate']} | {r.get('wide_learning_rate') or '-'} | "
                f"{r['pos_weight_cap']} | {r['val_micro_f1']:.4f} | {r['val_precision_at_1']:.4f} |"
            )
    lines += [
        "",
        "Calibration (expected calibration error over all sample x label probabilities): "
        f"raw {m['ece_raw']:.4f}, "
        f"after temperature scaling {m['ece_temperature_scaled']:.4f}.",
        "",
        "Per-label precision, recall, F1 and support: `metrics_test.json`; plots in `plots/`.",
        "",
        "## Limitations",
        "",
    ]
    lines += [f"- {x}" for x in t["limits"]]
    lines += ["", "## Weights", "", f"Served files (`{args.artifacts.as_posix()}`):", ""]
    for name, w in head.get("artifact_files", {}).items():
        lines.append(f"- `{name}`: {w['bytes']:,} bytes, sha256 `{w['sha256']}`")
    lines += ["", "Full-precision files in the run folder (not committed):", ""]
    for name, w in head["weights"].items():
        lines.append(f"- `{name}`: {w['bytes']:,} bytes, sha256 `{w['sha256']}`")
    lines += [
        "",
        "## Licence",
        "",
        "Our trained weights are part of this repository and follow its terms. The input encoder "
        "BAAI/bge-small-en-v1.5 is MIT-licensed. Training data licences are listed above.",
        "",
    ]
    (run / "MODEL_CARD.md").write_text("\n".join(lines))
    print((run / "MODEL_CARD.md").read_text())


if __name__ == "__main__":
    main()
