"""Training hyperparameters in one place. Each model has a JSON file in training/configs/; any field can be
overridden on the command line, e.g. `--set dropout=0.2 epochs=10`.

After training, the values that inference needs (hidden sizes, dropout, decision threshold, temperature,
label list) are written to the run's head.json, and the backend reads that file when it loads the model.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


@dataclass
class TrainConfig:
    name: str  # run name, e.g. "research_area"
    data_dir: str  # processed splits: train/val/test.parquet + labels.json
    embeddings_dir: str  # cached embeddings: {train,val,test}/shard_*.npy
    hidden_sizes: list[int] = field(default_factory=lambda: [1024, 512])  # [] = logistic regression
    dropout: float = 0.3  # share of hidden units dropped while training
    learning_rate: float = 0.002  # peak learning rate of AdamW
    weight_decay: float = 0.0001  # AdamW weight decay (shrinks weights a little each step)
    batch_size: int = 1024  # embeddings per gradient step
    epochs: int = 30  # upper limit; early stopping usually ends sooner
    warmup_epochs: float = 1.0  # learning rate rises linearly for this long, then follows a cosine decay
    patience: int = 4  # stop after this many epochs without a better validation micro-F1
    pos_weight_cap: float = 10.0  # class weighting for rare labels; 0 turns it off
    default_threshold: float = 0.5  # replaced by the threshold tuned on validation after training
    seed: int = 13
    threads: int = 32  # CPU threads for PyTorch
    primary_column: str = "primary"  # column with each sample's primary label ("" if none)
    tfidf_dir: str = ""  # TF-IDF features from tfidf_features.py -> wide & deep model; "" = MLP only
    wide_learning_rate: float = 0.002  # peak learning rate of the wide (TF-IDF) weights

    @classmethod
    def load(cls, path: Path, overrides: list[str] | None = None) -> TrainConfig:
        values = json.loads(Path(path).read_text())
        for item in overrides or []:
            key, raw = item.split("=", 1)
            values[key] = json.loads(raw) if raw[:1] in "[{0123456789-" or raw in ("true", "false") else raw
        known = {f.name for f in fields(cls)}
        unknown = set(values) - known
        if unknown:
            raise ValueError(f"unknown config keys: {sorted(unknown)}")
        return cls(**values)

    def to_dict(self) -> dict:
        return asdict(self)
