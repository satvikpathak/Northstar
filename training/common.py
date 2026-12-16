"""Shared helpers for the training scripts: data loading, multi-label metrics, thresholds, calibration."""

from __future__ import annotations

import hashlib
import json
import os
import platform
from pathlib import Path

import numpy as np
import pandas as pd


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hardware() -> dict:
    info = {
        "machine": platform.machine(),
        "cpus_visible": os.cpu_count(),
        "python": platform.python_version(),
    }
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                info["cpu_model"] = line.split(":", 1)[1].strip()
                break
        mem = Path("/proc/meminfo").read_text().splitlines()[0]
        info["host_mem_total"] = mem.split(":", 1)[1].strip()
    except OSError:
        pass
    try:
        import torch

        info["torch"] = torch.__version__
        info["torch_threads"] = torch.get_num_threads()
        info["cuda"] = bool(torch.cuda.is_available())
    except ImportError:
        pass
    return info


def load_embeddings(emb_dir: Path) -> np.ndarray:
    shards = sorted(Path(emb_dir).glob("shard_*.npy"))
    shards = [s for s in shards if not s.name.endswith(".tmp.npy")]
    if not shards:
        raise FileNotFoundError(f"no shards in {emb_dir}")
    return np.concatenate([np.load(s) for s in shards]).astype(np.float32, copy=False)


def load_split(processed: Path, emb_root: Path, split: str, label_codes: list[str]):
    df = pd.read_parquet(Path(processed) / f"{split}.parquet")
    x = load_embeddings(Path(emb_root) / split)
    if len(x) != len(df):
        raise ValueError(f"{split}: {len(x)} embeddings for {len(df)} rows")
    index = {c: i for i, c in enumerate(label_codes)}
    y = np.zeros((len(df), len(label_codes)), dtype=np.uint8)
    for row, labels in enumerate(df["labels"]):
        for c in labels:
            y[row, index[c]] = 1
    return df, x, y


# ---------------------------------------------------------------- metrics


def f1_scores(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    tp = (y_true & y_pred).sum(0).astype(np.float64)
    fp = ((1 - y_true) & y_pred).sum(0).astype(np.float64)
    fn = (y_true & (1 - y_pred)).sum(0).astype(np.float64)
    micro_p = tp.sum() / max(tp.sum() + fp.sum(), 1)
    micro_r = tp.sum() / max(tp.sum() + fn.sum(), 1)
    micro_f1 = 2 * micro_p * micro_r / max(micro_p + micro_r, 1e-12)
    p = np.divide(tp, tp + fp, out=np.zeros_like(tp), where=(tp + fp) > 0)
    r = np.divide(tp, tp + fn, out=np.zeros_like(tp), where=(tp + fn) > 0)
    f1 = np.divide(2 * p * r, p + r, out=np.zeros_like(tp), where=(p + r) > 0)
    support = y_true.sum(0)
    present = support > 0
    return {
        "micro_precision": float(micro_p),
        "micro_recall": float(micro_r),
        "micro_f1": float(micro_f1),
        "macro_f1": float(f1[present].mean()) if present.any() else 0.0,
        "per_label": {"precision": p, "recall": r, "f1": f1, "support": support},
    }


def predict_with_threshold(probs: np.ndarray, threshold) -> np.ndarray:
    """Labels with prob >= threshold; always at least the top-1 label (every paper has a category)."""
    pred = (probs >= threshold).astype(np.uint8)
    top = probs.argmax(1)
    pred[np.arange(len(probs)), top] = 1
    return pred


def best_global_threshold(y: np.ndarray, probs: np.ndarray, grid=None) -> tuple[float, float]:
    grid = grid if grid is not None else np.round(np.arange(0.05, 0.96, 0.025), 3)
    best = (0.5, -1.0)
    for t in grid:
        f = f1_scores(y, predict_with_threshold(probs, t))["micro_f1"]
        if f > best[1]:
            best = (float(t), f)
    return best


def precision_at_k(y: np.ndarray, probs: np.ndarray, k: int) -> float:
    topk = np.argpartition(-probs, kth=min(k, probs.shape[1] - 1), axis=1)[:, :k]
    hits = np.take_along_axis(y, topk, axis=1).sum(1)
    return float((hits / k).mean())


def recall_at_k(y: np.ndarray, probs: np.ndarray, k: int) -> float:
    topk = np.argpartition(-probs, kth=min(k, probs.shape[1] - 1), axis=1)[:, :k]
    hits = np.take_along_axis(y, topk, axis=1).sum(1)
    return float((hits / np.maximum(y.sum(1), 1)).mean())


def primary_topk_accuracy(primary_idx: np.ndarray, probs: np.ndarray, k: int) -> float:
    """Share of samples whose primary label is among the k highest-scoring labels (only samples whose
    primary label is in the label set; primary_idx = -1 marks the others)."""
    mask = primary_idx >= 0
    order = np.argsort(-probs[mask], axis=1)[:, :k]
    return float((order == primary_idx[mask, None]).any(1).mean())


def expected_calibration_error(y: np.ndarray, probs: np.ndarray, bins: int = 15) -> tuple[float, list]:
    """ECE over all (sample, label) probabilities, equal-width bins. Returns ece and reliability rows."""
    p = probs.ravel()
    t = y.ravel().astype(np.float64)
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    count = np.bincount(idx, minlength=bins).astype(np.float64)
    conf = np.bincount(idx, weights=p, minlength=bins)
    acc = np.bincount(idx, weights=t, minlength=bins)
    rows, ece = [], 0.0
    for b in range(bins):
        if count[b] == 0:
            continue
        c, a = conf[b] / count[b], acc[b] / count[b]
        ece += count[b] / len(p) * abs(c - a)
        rows.append(
            {
                "bin_lo": float(edges[b]),
                "bin_hi": float(edges[b + 1]),
                "n": int(count[b]),
                "mean_prob": float(c),
                "frac_positive": float(a),
            }
        )
    return float(ece), rows


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    """One temperature T for all labels minimising unweighted BCE on validation logits (grid + refine)."""

    def nll(temp: float) -> float:
        p = np.clip(sigmoid(logits / temp), 1e-7, 1 - 1e-7)
        return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())

    grid = np.exp(np.linspace(np.log(0.25), np.log(8.0), 41))
    best = min(grid, key=nll)
    fine = np.linspace(best * 0.85, best * 1.15, 31)
    return float(min(fine, key=nll))


def full_report(
    y: np.ndarray, probs: np.ndarray, threshold, label_codes: list[str], primary_idx: np.ndarray | None = None
) -> dict:
    pred = predict_with_threshold(probs, threshold)
    f = f1_scores(y, pred)
    per = f.pop("per_label")
    out = {
        **f,
        "threshold": threshold if np.isscalar(threshold) else "per_label",
        "n_samples": int(len(y)),
        "n_labels": len(label_codes),
        "labels_per_sample_true": float(y.sum(1).mean()),
        "labels_per_sample_pred": float(pred.sum(1).mean()),
    }
    for k in (1, 3, 5):
        out[f"precision_at_{k}"] = precision_at_k(y, probs, k)
        out[f"recall_at_{k}"] = recall_at_k(y, probs, k)
    if primary_idx is not None:
        out["primary_top1_accuracy"] = primary_topk_accuracy(primary_idx, probs, 1)
        out["primary_top3_accuracy"] = primary_topk_accuracy(primary_idx, probs, 3)
        out["primary_top5_accuracy"] = primary_topk_accuracy(primary_idx, probs, 5)
        out["primary_in_label_set"] = int((primary_idx >= 0).sum())
    out["per_label"] = [
        {
            "label": c,
            "precision": round(float(per["precision"][i]), 4),
            "recall": round(float(per["recall"][i]), 4),
            "f1": round(float(per["f1"][i]), 4),
            "support": int(per["support"][i]),
        }
        for i, c in enumerate(label_codes)
    ]
    return out


def write_json(path: Path, obj) -> None:
    Path(path).write_text(json.dumps(obj, indent=1, default=float))
