"""Fine-tune the bge-small sentence encoder end to end for Model A (arXiv categories).

Until now the encoder was frozen and only our layers on top learned. Here every weight of the encoder
(BERT-style transformer, 12 layers, 384 wide, 33M parameters) is trained together with a new output layer:

    title + abstract --tokenizer--> up to 256 word pieces --bge-small encoder--> [CLS] vector (384)
        --Dropout--Linear--> 146 scores (one per category) --sigmoid--> probabilities

Loss: binary cross-entropy per category (multi-label). Optimiser: AdamW with
  * layer-wise learning-rate decay: the output layer learns fastest, the top encoder layer at lr_encoder,
    each lower layer at layer_decay times the layer above (lower layers hold general language knowledge);
  * linear warm-up, then linear decay to zero.
Every so many steps we score a fixed 20,000-paper slice of the VALIDATION split and keep the weights with the
best precision@1; training stops early after `patience` checks without improvement. Test is never read.

Example (training image, data under /data):
    python training/finetune_encoder.py --config training/configs/research_area_finetune.json
"""

from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn


@dataclass
class FinetuneConfig:
    name: str = "research_area_finetune"
    data_dir: str = "/data/processed/arxiv"
    model_dir: str = "/data/hf/bge-small-en-v1.5"  # local copy of BAAI/bge-small-en-v1.5 (MIT)
    max_len: int = 256  # word pieces per text; longer texts are cut
    train_rows: int = 400_000  # random subset of the 1.1M training papers
    epochs: int = 1
    batch_size: int = 32
    lr_encoder: float = 5e-5  # top encoder layer
    lr_head: float = 1e-3  # new output layer
    layer_decay: float = 0.85  # each lower layer: lr x 0.85
    weight_decay: float = 0.01
    warmup_fraction: float = 0.05
    dropout: float = 0.1  # before the output layer
    # dropout inside the encoder: 0, because on this CPU it makes training 3-5x slower (attention dropout
    # forces a slow attention kernel: 10.5 vs 53.8 samples/s measured); one pass overfits little
    encoder_dropout: float = 0.0
    eval_every: int = 1500  # steps between validation checks
    eval_rows: int = 20_000
    patience: int = 4  # validation checks without improvement before stopping
    threads: int = 48
    bf16: bool = True  # bfloat16 autocast on CPU (the EPYC CPU supports AVX512-BF16)
    seed: int = 13
    out_root: str = "training/runs"

    @classmethod
    def load(cls, path: Path, overrides: list[str]) -> FinetuneConfig:
        values = json.loads(Path(path).read_text())
        for item in overrides:
            key, raw = item.split("=", 1)
            try:
                values[key] = json.loads(raw)  # numbers, true/false, lists
            except json.JSONDecodeError:
                values[key] = raw  # plain text such as a run name
        return cls(**values)


class FineTunedClassifier(nn.Module):
    """bge-small encoder + dropout + one Linear layer on the [CLS] vector."""

    def __init__(self, encoder: nn.Module, num_labels: int, dropout: float):
        super().__init__()
        self.encoder = encoder
        self.dropout = nn.Dropout(dropout)
        self.head = nn.Linear(encoder.config.hidden_size, num_labels)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        return self.head(self.dropout(hidden[:, 0]))  # [CLS] token, as bge uses for sentence vectors


def multi_hot(labels: pd.Series, codes: list[str]) -> np.ndarray:
    index = {c: i for i, c in enumerate(codes)}
    y = np.zeros((len(labels), len(codes)), dtype=np.float32)
    for row, ls in enumerate(labels):
        for c in ls:
            if c in index:
                y[row, index[c]] = 1.0
    return y


def param_groups(model: FineTunedClassifier, cfg: FinetuneConfig) -> list[dict]:
    """Layer-wise learning rates: head > top layer > ... > embeddings. No weight decay on biases/LayerNorm."""
    layers = model.encoder.encoder.layer
    groups = []

    def add(module: nn.Module, lr: float) -> None:
        decay = [p for n, p in module.named_parameters() if p.ndim > 1]
        no_decay = [p for n, p in module.named_parameters() if p.ndim <= 1]
        groups.append({"params": decay, "lr": lr, "weight_decay": cfg.weight_decay})
        groups.append({"params": no_decay, "lr": lr, "weight_decay": 0.0})

    add(model.head, cfg.lr_head)
    for depth, layer in enumerate(reversed(layers)):  # depth 0 = top layer
        add(layer, cfg.lr_encoder * cfg.layer_decay**depth)
    add(model.encoder.embeddings, cfg.lr_encoder * cfg.layer_decay ** len(layers))
    if getattr(model.encoder, "pooler", None) is not None:
        model.encoder.pooler.requires_grad_(False)  # unused: we read the [CLS] hidden state directly
    return groups


@torch.no_grad()
def predict_logits(model, tokenizer, texts: list[str], cfg: FinetuneConfig, batch: int = 128) -> np.ndarray:
    model.eval()
    out = []
    for start in range(0, len(texts), batch):
        enc = tokenizer(
            texts[start : start + batch],
            truncation=True,
            max_length=cfg.max_len,
            padding=True,
            return_tensors="pt",
        )
        with torch.autocast("cpu", dtype=torch.bfloat16, enabled=cfg.bf16):
            logits = model(enc["input_ids"], enc["attention_mask"])
        out.append(logits.float().numpy())
    model.train()
    return np.concatenate(out)


def scores(y: np.ndarray, logits: np.ndarray) -> dict:
    """precision@1, precision@3 and the best micro-F1 over global thresholds (as in the other runs)."""
    top = np.argsort(-logits, axis=1)[:, :3]
    yb = y.astype(bool)
    p1 = float(yb[np.arange(len(y)), top[:, 0]].mean())
    p3 = float(np.take_along_axis(yb, top, 1).mean())
    probs = 1 / (1 + np.exp(-logits))
    best = (0.0, 0.5)
    for t in np.arange(0.05, 0.96, 0.025):
        pred = probs >= t
        pred[np.arange(len(y)), top[:, 0]] = True  # the top label always counts as predicted
        tp = (pred & yb).sum()
        f1 = 2 * tp / (pred.sum() + yb.sum())
        best = max(best, (float(f1), round(float(t), 3)))
    return {"precision_at_1": p1, "precision_at_3": p3, "micro_f1": best[0], "threshold": best[1]}


def main() -> None:
    from safetensors.torch import save_file
    from transformers import AutoModel, AutoTokenizer

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--set", nargs="*", default=[], help="override config values, e.g. train_rows=1000")
    args = ap.parse_args()
    cfg = FinetuneConfig.load(args.config, args.set)
    torch.set_num_threads(cfg.threads)
    torch.manual_seed(cfg.seed)
    rng = np.random.default_rng(cfg.seed)
    run = Path(cfg.out_root) / cfg.name / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run.mkdir(parents=True)

    data = Path(cfg.data_dir)
    codes = [x["code"] for x in json.loads((data / "labels.json").read_text())]
    train = pd.read_parquet(data / "train.parquet", columns=["text", "labels"])
    train = train.iloc[rng.permutation(len(train))[: cfg.train_rows]].reset_index(drop=True)
    val = pd.read_parquet(data / "val.parquet", columns=["text", "labels"])
    eval_idx = np.sort(rng.choice(len(val), min(cfg.eval_rows, len(val)), replace=False))
    y_train = multi_hot(train["labels"], codes)
    y_val = multi_hot(val["labels"], codes)
    texts_train = train["text"].tolist()
    texts_eval = val["text"].iloc[eval_idx].tolist()

    tokenizer = AutoTokenizer.from_pretrained(cfg.model_dir)
    encoder = AutoModel.from_pretrained(
        cfg.model_dir,
        attention_probs_dropout_prob=cfg.encoder_dropout,
        hidden_dropout_prob=cfg.encoder_dropout,
    )
    model = FineTunedClassifier(encoder, len(codes), cfg.dropout)
    optimiser = torch.optim.AdamW(param_groups(model, cfg))
    steps_per_epoch = math.ceil(len(texts_train) / cfg.batch_size)
    total = steps_per_epoch * cfg.epochs
    warmup = max(1, int(cfg.warmup_fraction * total))
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimiser, lambda s: min((s + 1) / warmup, max(0.0, (total - s) / max(1, total - warmup)))
    )
    loss_fn = nn.BCEWithLogitsLoss()
    config_out = {
        **asdict(cfg),
        "num_labels": len(codes),
        "train_rows_used": len(texts_train),
        "steps": total,
    }
    config_out["num_parameters"] = sum(p.numel() for p in model.parameters())
    (run / "config.json").write_text(json.dumps(config_out, indent=1))
    print(f"RUN_DIR {run}  steps {total}", flush=True)

    best_p1, best_step, checks_without_gain, step, t0 = -1.0, 0, 0, 0, time.time()
    log = (run / "train_log.jsonl").open("a")
    model.train()
    stop = False
    for epoch in range(cfg.epochs):
        order = rng.permutation(len(texts_train))
        for start in range(0, len(order), cfg.batch_size):
            rows = order[start : start + cfg.batch_size]
            enc = tokenizer(
                [texts_train[i] for i in rows],
                truncation=True,
                max_length=cfg.max_len,
                padding=True,
                return_tensors="pt",
            )
            with torch.autocast("cpu", dtype=torch.bfloat16, enabled=cfg.bf16):
                logits = model(enc["input_ids"], enc["attention_mask"])
            loss = loss_fn(logits.float(), torch.from_numpy(y_train[rows]))
            optimiser.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimiser.step()
            schedule.step()
            step += 1
            if step % 100 == 0:
                rate = step / (time.time() - t0)
                print(f"step {step}/{total} loss {loss.item():.4f} {rate:.2f} steps/s", flush=True)
            if step % cfg.eval_every == 0 or step == total:
                s = scores(y_val[eval_idx], predict_logits(model, tokenizer, texts_eval, cfg))
                record = {
                    "step": step,
                    "epoch": epoch + 1,
                    "train_loss": loss.item(),
                    **{f"val_{k}": v for k, v in s.items()},
                }
                record["elapsed_s"] = round(time.time() - t0, 1)
                log.write(json.dumps(record) + "\n")
                log.flush()
                print(json.dumps(record), flush=True)
                if s["precision_at_1"] > best_p1:
                    best_p1, best_step, checks_without_gain = s["precision_at_1"], step, 0
                    save_file(
                        {k: v.contiguous() for k, v in model.state_dict().items()},
                        str(run / "model.safetensors"),
                    )
                else:
                    checks_without_gain += 1
                    if checks_without_gain >= cfg.patience:
                        print(f"early stop at step {step}; best step {best_step}", flush=True)
                        stop = True
                        break
        if stop:
            break

    # best weights -> full validation split (61k papers), saved for later choices (ensembles, thresholds)
    from safetensors.torch import load_file

    model.load_state_dict(load_file(str(run / "model.safetensors")))
    val_logits = predict_logits(model, tokenizer, val["text"].tolist(), cfg)
    np.save(run / "val_logits.npy", val_logits.astype(np.float32))
    metrics = {
        **scores(y_val, val_logits),
        "best_step": best_step,
        "train_wall_seconds": round(time.time() - t0, 1),
    }
    (run / "metrics_val.json").write_text(json.dumps(metrics, indent=1))
    tokenizer.save_pretrained(run / "tokenizer")
    print("VAL " + json.dumps(metrics), flush=True)


if __name__ == "__main__":
    main()
