"""Train the multi-label classifier head (model.py) on cached sentence embeddings.

Used for both trained models:
    Model A (research area): python training/train_classifier.py --config training/configs/research_area.json
    Model B (HF task types): python training/train_classifier.py --config training/configs/task_types.json
    Logistic-regression baseline: add  --set hidden_sizes=[] name=research_area_linear
    Wide & deep model (MLP + TF-IDF words): the configs set tfidf_dir, see model.WideDeepClassifier

How training works, in plain words:
  * Loss: binary cross-entropy on each label's logit (BCEWithLogitsLoss). Every label is its own yes/no
    question. Rare labels get a larger weight on their positive examples (pos_weight = sqrt(#neg / #pos),
    capped by pos_weight_cap), so the network cannot score well by always answering "no" for them.
  * Optimiser: AdamW (Adam with weight decay). The learning rate warms up linearly for warmup_epochs, then
    falls along a cosine curve to zero at the last epoch.
  * Model selection: after every epoch we score the validation split. Micro-F1 counts every (sample, label)
    decision together; we pick the decision threshold that gives the best validation micro-F1 and keep the
    epoch with the best value. Training stops early after `patience` epochs without improvement.
  * Calibration: one temperature T is fitted on validation so that sigmoid(logit / T) gives honest
    probabilities (the class weighting makes raw probabilities too high).
  * Test: the threshold and temperature chosen on validation are applied unchanged to the test split,
    which is never used for any choice.

Outputs, in training/runs/<name>/<UTC time>/: config.json, train_log.jsonl (one line per epoch),
metrics_val.json, metrics_test.json, head.json (what inference needs), model.safetensors, model.pt and
model.onnx (embedding in, calibrated probabilities out). Plots come from evaluate.py.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import torch
from torch import nn

from common import (
    best_global_threshold,
    expected_calibration_error,
    fit_temperature,
    full_report,
    hardware,
    load_split,
    sha256_file,
    sigmoid,
    write_json,
)
from config import TrainConfig
from model import ClassifierHead, WideDeepClassifier


def class_weights(y_train: np.ndarray, cap: float) -> torch.Tensor | None:
    """pos_weight per label = sqrt(negatives / positives), between 1 and cap. None = no weighting."""
    if cap <= 0:
        return None
    positives = y_train.sum(0).astype(np.float64)
    negatives = len(y_train) - positives
    weights = np.clip(np.sqrt(negatives / np.maximum(positives, 1)), 1.0, cap)
    return torch.tensor(weights, dtype=torch.float32)


def warmup_cosine(step: int, warmup_steps: int, total_steps: int) -> float:
    """Learning-rate multiplier: linear warm-up, then cosine decay from 1 to 0."""
    if step < warmup_steps:
        return (step + 1) / warmup_steps
    progress = (step - warmup_steps) / max(total_steps - warmup_steps, 1)
    return 0.5 * (1 + math.cos(math.pi * progress))


def model_inputs(x: np.ndarray, words: sp.csr_matrix | None, rows) -> tuple[torch.Tensor, ...]:
    """The tensors the model takes for some rows: the embeddings, plus (wide & deep only) the rows'
    TF-IDF terms in the flat form nn.EmbeddingBag reads: term ids, where each row starts, TF-IDF values."""
    embeddings = torch.from_numpy(np.ascontiguousarray(x[rows]))
    if words is None:
        return (embeddings,)
    part = words[rows]
    return (
        embeddings,
        torch.from_numpy(part.indices.astype(np.int64)),
        torch.from_numpy(part.indptr[:-1].astype(np.int64)),
        torch.from_numpy(part.data.astype(np.float32)),
    )


@torch.no_grad()
def predict_logits(model: nn.Module, x: np.ndarray, words: sp.csr_matrix | None = None, batch: int = 8192):
    model.eval()
    return np.concatenate(
        [model(*model_inputs(x, words, slice(i, i + batch))).numpy() for i in range(0, len(x), batch)]
    )


def train_one_epoch(model, loss_fn, optimisers, schedulers, x, words, y, cfg, gen) -> float:
    """One pass over the training rows in a new random order, one optimiser step per batch."""
    model.train()
    order = torch.randperm(len(x), generator=gen).numpy()  # new random order every epoch
    total_loss = 0.0
    for start in range(0, len(order), cfg.batch_size):
        idx = order[start : start + cfg.batch_size]
        logits = model(*model_inputs(x, words, idx))
        loss = loss_fn(logits, torch.from_numpy(y[idx]).float())
        for optimiser in optimisers:
            optimiser.zero_grad(set_to_none=True)
        loss.backward()  # gradients of the loss for every weight
        for optimiser, scheduler in zip(optimisers, schedulers, strict=True):
            optimiser.step()  # Adam update
            scheduler.step()  # next learning rate
        total_loss += loss.item() * len(idx)
    return total_loss / len(order)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--set", nargs="*", default=[], help="overrides, e.g. dropout=0.2 hidden_sizes=[]")
    ap.add_argument("--runs", type=Path, default=Path("training/runs"))
    args = ap.parse_args()
    cfg = TrainConfig.load(args.config, args.set)

    torch.manual_seed(cfg.seed)
    np.random.seed(cfg.seed)
    torch.set_num_threads(cfg.threads)
    started = datetime.now(UTC)
    run_dir = args.runs / cfg.name / started.strftime("%Y%m%dT%H%M%SZ")
    run_dir.mkdir(parents=True, exist_ok=True)

    # ---- data: embeddings (x) and multi-hot label matrices (y) for each split
    data_dir, emb_dir = Path(cfg.data_dir), Path(cfg.embeddings_dir)
    label_info = json.loads((data_dir / "labels.json").read_text())
    codes = [item["code"] for item in label_info]
    df_tr, x_tr, y_tr = load_split(data_dir, emb_dir, "train", codes)
    df_va, x_va, y_va = load_split(data_dir, emb_dir, "val", codes)
    df_te, x_te, y_te = load_split(data_dir, emb_dir, "test", codes)
    print(f"train={len(x_tr)} val={len(x_va)} test={len(x_te)} labels={len(codes)}")
    w_tr = w_va = w_te = None  # TF-IDF rows (wide & deep only)
    if cfg.tfidf_dir:
        w_tr, w_va, w_te = (
            sp.load_npz(Path(cfg.tfidf_dir) / f"{s}.npz").tocsr() for s in ("train", "val", "test")
        )
        assert w_tr.shape[0] == len(x_tr) and w_va.shape[0] == len(x_va) and w_te.shape[0] == len(x_te)

    # ---- model, loss, optimiser, learning-rate schedule
    if cfg.tfidf_dir:
        model = WideDeepClassifier(x_tr.shape[1], w_tr.shape[1], len(codes), cfg.hidden_sizes, cfg.dropout)
        # MLP weights: AdamW. Word weights: SparseAdam, which updates only the rows of the words that occur
        # in the batch (a few thousand of 200,000), so a step costs little despite 29 million word weights.
        optimisers = [
            torch.optim.AdamW(model.deep.parameters(), lr=cfg.learning_rate, weight_decay=cfg.weight_decay),
            torch.optim.SparseAdam(model.wide.parameters(), lr=cfg.wide_learning_rate),
        ]
    else:
        model = ClassifierHead(x_tr.shape[1], len(codes), cfg.hidden_sizes, cfg.dropout)
        optimisers = [
            torch.optim.AdamW(model.parameters(), lr=cfg.learning_rate, weight_decay=cfg.weight_decay)
        ]
    pos_weight = class_weights(y_tr, cfg.pos_weight_cap)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    steps_per_epoch = math.ceil(len(x_tr) / cfg.batch_size)
    warmup, total = int(steps_per_epoch * cfg.warmup_epochs), steps_per_epoch * cfg.epochs
    schedulers = [
        torch.optim.lr_scheduler.LambdaLR(opt, lambda s: warmup_cosine(s, warmup, total))
        for opt in optimisers
    ]

    n_params = sum(p.numel() for p in model.parameters())
    write_json(
        run_dir / "config.json",
        {
            **cfg.to_dict(),
            "num_parameters": n_params,
            "num_labels": len(codes),
            "train_rows": len(x_tr),
            "val_rows": len(x_va),
            "test_rows": len(x_te),
            "embedding_model": "BAAI/bge-small-en-v1.5",
            "embedding_dim": int(x_tr.shape[1]),
            "pos_weight_range": [float(pos_weight.min()), float(pos_weight.max())]
            if pos_weight is not None
            else None,
            "loss": "BCEWithLogitsLoss" + (" with pos_weight" if pos_weight is not None else ""),
            "optimiser": "AdamW" + (" (MLP) + SparseAdam (word weights)" if cfg.tfidf_dir else ""),
            "schedule": "linear warm-up + cosine decay",
            "started_utc": started.isoformat(),
            "hardware": hardware(),
        },
    )
    print(model)
    print(f"{n_params:,} trainable parameters")

    # ---- training loop with early stopping on validation micro-F1
    gen = torch.Generator().manual_seed(cfg.seed)
    best_f1, best_epoch, best_state, epochs_without_gain = -1.0, 0, None, 0
    train_start = time.perf_counter()
    for epoch in range(1, cfg.epochs + 1):
        t0 = time.perf_counter()
        train_loss = train_one_epoch(model, loss_fn, optimisers, schedulers, x_tr, w_tr, y_tr, cfg, gen)
        train_seconds = time.perf_counter() - t0
        logits_va = predict_logits(model, x_va, w_va)
        val_loss = float(loss_fn(torch.from_numpy(logits_va), torch.from_numpy(y_va).float()))
        probs_va = sigmoid(logits_va)
        threshold, val_f1 = best_global_threshold(y_va, probs_va)
        report = full_report(y_va, probs_va, threshold, codes)
        record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "val_loss": val_loss,
            "val_micro_f1": val_f1,
            "val_macro_f1": report["macro_f1"],
            "val_precision_at_1": report["precision_at_1"],
            "val_threshold": threshold,
            "learning_rate": schedulers[0].get_last_lr()[0],
            "epoch_train_seconds": round(train_seconds, 2),
            "epoch_total_seconds": round(time.perf_counter() - t0, 2),
            "ts_utc": datetime.now(UTC).isoformat(),
        }
        with (run_dir / "train_log.jsonl").open("a") as fh:
            fh.write(json.dumps(record) + "\n")
        print(json.dumps(record), flush=True)
        if val_f1 > best_f1 + 1e-4:
            best_f1, best_epoch, epochs_without_gain = val_f1, epoch, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            epochs_without_gain += 1
            if epochs_without_gain >= cfg.patience:
                print(f"early stop at epoch {epoch}; best epoch {best_epoch}")
                break
    train_wall = time.perf_counter() - train_start
    model.load_state_dict(best_state)

    # ---- calibration and threshold, chosen on validation only
    logits_va = predict_logits(model, x_va, w_va)
    temperature = fit_temperature(logits_va, y_va.astype(np.float64))
    probs_va = sigmoid(logits_va / temperature)
    threshold, _ = best_global_threshold(y_va, probs_va)

    # ---- final test evaluation (test split used here only)
    index = {c: i for i, c in enumerate(codes)}

    def primary_index(df):
        if not cfg.primary_column or cfg.primary_column not in df.columns:
            return None
        return np.array([index.get(p, -1) for p in df[cfg.primary_column]], dtype=np.int64)

    logits_te = predict_logits(model, x_te, w_te)
    probs_te = sigmoid(logits_te / temperature)
    test = full_report(y_te, probs_te, threshold, codes, primary_index(df_te))
    ece_raw, _ = expected_calibration_error(y_te, sigmoid(logits_te))
    ece_cal, reliability = expected_calibration_error(y_te, probs_te)
    test.update(
        {
            "split": "test",
            "ece_raw": ece_raw,
            "ece_temperature_scaled": ece_cal,
            "temperature": temperature,
            "reliability_temperature_scaled": reliability,
            "best_epoch": best_epoch,
            "epochs_run": epoch,
            "train_wall_seconds": round(train_wall, 1),
        }
    )
    val = full_report(y_va, probs_va, threshold, codes, primary_index(df_va))
    val["split"] = "val"
    write_json(run_dir / "metrics_test.json", test)
    write_json(run_dir / "metrics_val.json", val)
    np.save(run_dir / "test_probs.npy", probs_te.astype(np.float16))  # for evaluate.py; not committed
    np.save(run_dir / "val_logits.npy", logits_va / temperature)  # for ensembles chosen on validation
    np.save(run_dir / "test_logits.npy", logits_te / temperature)

    # ---- save weights (safetensors + PyTorch + ONNX) and the inference config head.json
    from safetensors.torch import save_file

    state = {k: v.contiguous() for k, v in model.state_dict().items()}
    torch.save(state, run_dir / "model.pt")
    save_file(state, str(run_dir / "model.safetensors"))
    if not cfg.tfidf_dir:  # the ONNX copy covers the embedding-only MLP
        export_onnx(model, temperature, x_tr.shape[1], run_dir / "model.onnx")
    head = {
        "name": cfg.name,
        "run_dir": run_dir.as_posix(),
        "embedding_model": "BAAI/bge-small-en-v1.5",
        "embedding_dim": int(x_tr.shape[1]),
        "hidden_sizes": cfg.hidden_sizes,
        "dropout": cfg.dropout,
        "threshold": threshold,
        "temperature": temperature,
        "labels": label_info,
        "weights": {},
    }
    if cfg.tfidf_dir:  # the wide part needs the same vocabulary and IDF weights at inference time
        head["wide"] = {
            "tfidf_dir": cfg.tfidf_dir,
            "vocabulary_size": int(w_tr.shape[1]),
            "vocabulary_sha256": sha256_file(Path(cfg.tfidf_dir) / "vocabulary.json"),
            "settings": json.loads((Path(cfg.tfidf_dir) / "settings.json").read_text()),
        }
    for name in ("model.safetensors", "model.pt", "model.onnx"):
        path = run_dir / name
        if path.exists():
            head["weights"][name] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    write_json(run_dir / "head.json", head)
    keys = (
        "micro_f1",
        "macro_f1",
        "precision_at_1",
        "precision_at_3",
        "primary_top1_accuracy",
        "primary_top3_accuracy",
        "ece_raw",
        "ece_temperature_scaled",
    )
    print("RUN_DIR", run_dir)
    print("TEST", json.dumps({k: test[k] for k in keys if k in test}))


def export_onnx(model: nn.Module, temperature: float, dim: int, path: Path) -> None:
    """ONNX graph: embedding (batch, dim) -> calibrated probabilities (batch, labels)."""

    class Calibrated(nn.Module):
        def __init__(self):
            super().__init__()
            self.head = model

        def forward(self, x):
            return torch.sigmoid(self.head(x) / temperature)

    model.eval()
    try:
        torch.onnx.export(
            Calibrated(),
            torch.zeros(1, dim),
            str(path),
            input_names=["embedding"],
            output_names=["probabilities"],
            opset_version=17,
            dynamo=False,
            dynamic_axes={"embedding": {0: "batch"}, "probabilities": {0: "batch"}},
        )
    except Exception as exc:  # noqa: BLE001 - ONNX is a convenience copy; the safetensors file is the source
        print(f"ONNX export failed: {exc}")


if __name__ == "__main__":
    main()
