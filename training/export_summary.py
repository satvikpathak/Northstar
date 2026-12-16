"""Export a finished run into training/artifacts/<model>/ for the app: the weights (model.safetensors,
model.onnx), head.json (labels, threshold, temperature, run_dir) and a compact summary.json with the training
curves and test metrics for the "Models we trained" page. Everything is copied from the run's own files.

Example:
    python training/export_summary.py --run-dir training/runs/research_area/<ts> \
        --out-dir training/artifacts/research_area --title "Research-area classifier"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np

from common import sha256_file


def save_hashed_vocabulary(terms: list[str], out: Path) -> None:
    """vocabulary_hash.npy (sorted 64-bit BLAKE2b hashes of the terms) + vocabulary_ids.npy (column of each):
    the server looks terms up by binary search instead of holding a 200,000-string dict in RAM. Same hash as
    term_hash in backend/app/trained_models/tfidf.py."""
    hashes = np.array(
        [int.from_bytes(hashlib.blake2b(t.encode("utf-8"), digest_size=8).digest(), "little") for t in terms],
        dtype=np.uint64,
    )
    if len(np.unique(hashes)) != len(hashes):
        raise ValueError("two vocabulary terms share a hash")
    order = np.argsort(hashes)
    np.save(out / "vocabulary_hash.npy", hashes[order])
    np.save(out / "vocabulary_ids.npy", order.astype(np.int32))


def export_wide_deep(run: Path, out: Path, head: dict) -> None:
    """Deep part -> model.safetensors (same layer names as the plain MLP). Wide part -> int8 weights with one
    float scale per vocabulary term (row): w ~= scale x q, q in -127..127. Also copies the TF-IDF files."""
    from safetensors.numpy import load_file, save_file

    state = load_file(str(run / "model.safetensors"))
    deep = {k.removeprefix("deep."): v for k, v in state.items() if k.startswith("deep.")}
    save_file(deep, str(out / "model.safetensors"))
    w = state["wide.weight"].astype(np.float32)  # (vocabulary, labels)
    scale = np.abs(w).max(axis=1) / 127.0
    scale[scale == 0] = 1.0
    q = np.clip(np.round(w / scale[:, None]), -127, 127).astype(np.int8)
    np.save(out / "wide_int8.npy", q)
    np.save(out / "wide_scale.npy", scale.astype(np.float32))
    tfidf = Path(head["wide"]["tfidf_dir"])
    for name in ("vocabulary.json", "idf.npy", "settings.json"):
        shutil.copyfile(tfidf / name, out / name)
    save_hashed_vocabulary(json.loads((tfidf / "vocabulary.json").read_text()), out)
    head["wide"]["int8_max_abs_error"] = float(np.abs(q * scale[:, None] - w).max())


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
            # wide & deep: size of the TF-IDF vocabulary of the wide part (None = embedding MLP only)
            "word_features": json.loads((run / "head.json").read_text())
            .get("wide", {})
            .get("vocabulary_size"),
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
    head = json.loads((run / "head.json").read_text())
    head["run_dir"] = run.as_posix()
    for stale in (
        "model.onnx",
        "wide_int8.npy",
        "wide_scale.npy",
        "vocabulary.json",
        "vocabulary_hash.npy",
        "vocabulary_ids.npy",
        "idf.npy",
        "settings.json",
    ):
        (out / stale).unlink(missing_ok=True)
    if "wide" in head:
        export_wide_deep(run, out, head)
    else:
        for name in ("model.safetensors", "model.onnx"):
            shutil.copyfile(run / name, out / name)
    head["artifact_files"] = {
        f.name: {"bytes": f.stat().st_size, "sha256": sha256_file(f)}
        for f in sorted(out.iterdir())
        if f.name not in ("head.json", "summary.json")
    }
    (out / "head.json").write_text(json.dumps(head, indent=1))
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(f"exported {run} -> {out}: {sorted(f.name for f in out.iterdir())}")


if __name__ == "__main__":
    main()
