"""Evaluate a finished run and draw its plots into <run-dir>/plots/.

Reads the run's train_log.jsonl, metrics_test.json and test_probs.npy, plus the processed test split.
Plots: loss and F1 curves per epoch, per-label F1 (sorted), F1 against training support, confusion of the
most common primary labels (top-1 prediction vs true primary), reliability diagram, and an optional 2-D PCA
of test embeddings coloured by group. With --compare it also writes a bar chart of model vs baselines.

Example:
    python training/evaluate.py --run-dir training/runs/research_area/<ts> \
        --data ~/data/projectpilot/processed/arxiv --emb ~/data/projectpilot/emb/arxiv \
        --compare "Logistic regression=training/runs/research_area_linear/<ts>" \
                  "TF-IDF + linear=training/runs/research_area_tfidf/<ts>"
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from common import expected_calibration_error, load_embeddings, write_json  # noqa: E402

ACCENT = "#2563eb"
SECOND = "#f97316"
MUTED = "#94a3b8"
plt.rcParams.update(
    {
        "figure.dpi": 110,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "font.size": 9,
    }
)


def curves(log: list[dict], out: Path, title: str, best_epoch: int) -> None:
    ep = [r["epoch"] for r in log]
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 3.6))
    a.plot(ep, [r["train_loss"] for r in log], "-o", ms=3, color=ACCENT, label="train loss")
    a.plot(ep, [r["val_loss"] for r in log], "-o", ms=3, color=SECOND, label="validation loss")
    a.set_xlabel("epoch")
    a.set_ylabel("loss (weighted BCE)")
    a.set_title(f"{title}: loss per epoch")
    a.legend()
    b.plot(ep, [r["val_micro_f1"] for r in log], "-o", ms=3, color=ACCENT, label="val micro-F1")
    b.plot(ep, [r["val_macro_f1"] for r in log], "-o", ms=3, color=SECOND, label="val macro-F1")
    b.plot(ep, [r["val_precision_at_1"] for r in log], "-o", ms=3, color=MUTED, label="val precision@1")
    best = next(r for r in log if r["epoch"] == best_epoch)  # as chosen by the trainer
    b.axvline(best["epoch"], color="k", lw=0.8, ls="--", alpha=0.6)
    b.annotate(
        f"best epoch {best['epoch']}",
        (best["epoch"], best["val_micro_f1"]),
        xytext=(4, -14),
        textcoords="offset points",
        fontsize=8,
    )
    b.set_xlabel("epoch")
    b.set_ylabel("score")
    b.set_title(f"{title}: validation metrics per epoch")
    b.legend()
    fig.tight_layout()
    fig.savefig(out / "curves.png")
    plt.close(fig)


def per_label_f1(per: pd.DataFrame, out: Path, title: str) -> None:
    per = per.sort_values("f1")
    h = max(4, 0.13 * len(per))
    fig, ax = plt.subplots(figsize=(7, h))
    ax.barh(per["label"], per["f1"], color=ACCENT, height=0.75)
    ax.set_xlim(0, 1)
    ax.set_xlabel("test F1")
    ax.tick_params(axis="y", labelsize=6)
    ax.set_title(f"{title}: per-label test F1 ({len(per)} labels)")
    ax.margins(y=0.002)
    fig.tight_layout()
    fig.savefig(out / "per_label_f1.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.scatter(per["train_support"], per["f1"], s=12, color=ACCENT, alpha=0.8)
    ax.set_xscale("log")
    ax.set_xlabel("training examples with the label (log)")
    ax.set_ylabel("test F1")
    ax.set_title(f"{title}: F1 against training support")
    for _, r in pd.concat([per.head(4), per.tail(3)]).iterrows():
        ax.annotate(
            r["label"], (r["train_support"], r["f1"]), fontsize=7, xytext=(3, 2), textcoords="offset points"
        )
    fig.tight_layout()
    fig.savefig(out / "f1_vs_support.png")
    plt.close(fig)


def confusion(primary: list[str], probs: np.ndarray, codes: list[str], out: Path, title: str, k: int = 20):
    top = pd.Series(primary).value_counts().index[:k].tolist()
    idx = {c: i for i, c in enumerate(codes)}
    pred = [codes[i] for i in probs.argmax(1)]
    mat = np.zeros((k, k + 1))
    for t, p in zip(primary, pred, strict=True):
        if t in top:
            mat[top.index(t), top.index(p) if p in top else k] += 1
    mat = mat / np.maximum(mat.sum(1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(9, 7.5))
    im = ax.imshow(mat, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(k + 1), top + ["(other)"], rotation=70, fontsize=7)
    ax.set_yticks(range(k), top, fontsize=7)
    ax.set_xlabel("top-1 predicted label")
    ax.set_ylabel("true primary label")
    ax.set_title(f"{title}: confusion of the {k} most common primary labels (row-normalised)")
    for i in range(k):
        for j in range(k + 1):
            if mat[i, j] >= 0.1:
                ax.text(
                    j,
                    i,
                    f"{mat[i, j]:.2f}",
                    ha="center",
                    va="center",
                    fontsize=5.5,
                    color="white" if mat[i, j] > 0.5 else "black",
                )
    fig.colorbar(im, ax=ax, fraction=0.03)
    fig.tight_layout()
    fig.savefig(out / "confusion_top_primary.png")
    plt.close(fig)
    del idx


def reliability(rows_raw: list, rows_cal: list, out: Path, title: str, ece_raw: float, ece_cal: float):
    fig, ax = plt.subplots(figsize=(4.8, 4.4))
    ax.plot([0, 1], [0, 1], color="k", lw=0.8, ls="--", label="perfect calibration")
    ax.plot(
        [r["mean_prob"] for r in rows_raw],
        [r["frac_positive"] for r in rows_raw],
        "-o",
        ms=3,
        color=SECOND,
        label=f"raw sigmoid (ECE {ece_raw:.4f})",
    )
    ax.plot(
        [r["mean_prob"] for r in rows_cal],
        [r["frac_positive"] for r in rows_cal],
        "-o",
        ms=3,
        color=ACCENT,
        label=f"temperature-scaled (ECE {ece_cal:.4f})",
    )
    ax.set_xlabel("predicted probability")
    ax.set_ylabel("observed frequency")
    ax.set_title(f"{title}: reliability (test)")
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(out / "reliability.png")
    plt.close(fig)


def pca_plot(x: np.ndarray, groups: list[str], out: Path, title: str, n: int = 8000, seed: int = 13):
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(x), size=min(n, len(x)), replace=False)
    xs = x[pick] - x[pick].mean(0)
    _, _, vt = np.linalg.svd(xs, full_matrices=False)
    z = xs @ vt[:2].T
    g = pd.Series(groups).iloc[pick].reset_index(drop=True)
    top = g.value_counts().index[:8]
    fig, ax = plt.subplots(figsize=(6.5, 5))
    cmap = plt.get_cmap("tab10")
    for i, name in enumerate(top):
        m = (g == name).to_numpy()
        ax.scatter(z[m, 0], z[m, 1], s=3, alpha=0.5, color=cmap(i), label=f"{name} ({m.sum()})")
    ax.set_xlabel("PC 1")
    ax.set_ylabel("PC 2")
    ax.set_title(f"{title}: 2-D PCA of {len(pick)} test embeddings")
    ax.legend(markerscale=4, fontsize=7)
    fig.tight_layout()
    fig.savefig(out / "pca_embeddings.png")
    plt.close(fig)


def compare(entries: list[tuple[str, dict]], out: Path, title: str) -> None:
    keys = [
        ("micro_f1", "micro-F1"),
        ("macro_f1", "macro-F1"),
        ("precision_at_1", "P@1"),
        ("primary_top3_accuracy", "primary top-3 acc."),
    ]
    keys = [(k, n) for k, n in keys if all(k in m for _, m in entries)]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    w = 0.8 / len(entries)
    colors = [ACCENT, SECOND, MUTED, "#10b981"]
    for i, (name, m) in enumerate(entries):
        xs = np.arange(len(keys)) + i * w
        vals = [m[k] for k, _ in keys]
        ax.bar(xs, vals, width=w, color=colors[i % len(colors)], label=name)
        for xv, v in zip(xs, vals, strict=True):
            ax.text(xv, v + 0.01, f"{v:.3f}", ha="center", fontsize=7)
    ax.set_xticks(np.arange(len(keys)) + w * (len(entries) - 1) / 2, [n for _, n in keys])
    ax.set_ylim(0, 1.05)
    ax.set_title(f"{title}: test metrics, model vs baselines")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "model_vs_baselines.png")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--emb", type=Path, default=None, help="embedding root, for the PCA plot")
    ap.add_argument("--title", default=None)
    ap.add_argument("--group-column", default="primary", help="column for confusion / PCA colouring")
    ap.add_argument("--compare", nargs="*", default=[], help='"Name=run_dir" entries for baselines')
    args = ap.parse_args()

    run = args.run_dir
    plots = run / "plots"
    plots.mkdir(exist_ok=True)
    title = args.title or run.parent.name
    log = [json.loads(line) for line in (run / "train_log.jsonl").read_text().splitlines() if line.strip()]
    metrics = json.loads((run / "metrics_test.json").read_text())
    labels = json.loads((args.data / "labels.json").read_text())
    codes = [x["code"] for x in labels]
    support = {x["code"]: x["train_support"] for x in labels}
    te = pd.read_parquet(args.data / "test.parquet")
    probs = np.load(run / "test_probs.npy").astype(np.float32)

    curves(log, plots, title, metrics["best_epoch"])
    per = pd.DataFrame(metrics["per_label"])
    per["train_support"] = per["label"].map(support)
    per_label_f1(per, plots, title)
    y = np.zeros((len(te), len(codes)), dtype=np.uint8)
    idx = {c: i for i, c in enumerate(codes)}
    for r, ls in enumerate(te["labels"]):
        for c in ls:
            y[r, idx[c]] = 1
    head = json.loads((run / "head.json").read_text())
    temp = head["temperature"]
    # Recover the raw probabilities from the calibrated ones for the reliability comparison.
    logit_cal = np.log(np.clip(probs, 1e-6, 1 - 1e-6) / np.clip(1 - probs, 1e-6, 1))
    raw = 1 / (1 + np.exp(-logit_cal * temp))
    ece_raw, rows_raw = expected_calibration_error(y, raw)
    ece_cal, rows_cal = expected_calibration_error(y, probs)
    reliability(rows_raw, rows_cal, plots, title, ece_raw, ece_cal)
    if args.group_column in te.columns:
        group = te[args.group_column]
        confusion(group.tolist(), probs, codes, plots, title)
    if args.emb is not None:
        x = load_embeddings(args.emb / "test")
        if args.group_column in te.columns:
            groups = te[args.group_column].map(lambda c: c.split(".")[0]).tolist()
        else:
            groups = [ls[0] if len(ls) else "none" for ls in te["labels"]]
        pca_plot(x, groups, plots, title)
    if args.compare:
        wide = bool(json.loads((args.run_dir / "config.json").read_text()).get("tfidf_dir"))
        ours = "Wide & deep network (ours)" if wide else "Neural MLP head (ours)"
        entries = [(ours, metrics)]
        for item in args.compare:
            name, path = item.split("=", 1)
            entries.append((name, json.loads((Path(path) / "metrics_test.json").read_text())))
        compare(entries, plots, title)
        write_json(
            run / "comparison.json",
            [
                {
                    "model": n,
                    **{
                        k: m.get(k)
                        for k in (
                            "micro_f1",
                            "macro_f1",
                            "precision_at_1",
                            "precision_at_3",
                            "primary_top1_accuracy",
                            "primary_top3_accuracy",
                        )
                    },
                }
                for n, m in entries
            ],
        )
    print("plots:", sorted(p.name for p in plots.glob("*.png")))


if __name__ == "__main__":
    main()
