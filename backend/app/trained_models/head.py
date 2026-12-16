"""Run a trained classifier head with numpy, layer by layer, exactly as training/model.py defines it.

The training script saves the PyTorch weights as model.safetensors and the settings inference needs
(hidden sizes, labels, decision threshold, temperature) as head.json. For hidden_sizes [h1, h2] the saved
layers are:

    layers.0  Linear(384 -> h1)     layers.1  LayerNorm(h1)    (layers.2 GELU, layers.3 Dropout: no weights)
    layers.4  Linear(h1 -> h2)      layers.5  LayerNorm(h2)    (layers.6 GELU, layers.7 Dropout)
    layers.8  Linear(h2 -> labels)

Dropout does nothing at inference time, so it is skipped. Probabilities are sigmoid(logits / temperature).

Called by: app.trained_models.service.
Calls: numpy only (no PyTorch at run time).
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np

_DTYPES = {"F32": np.float32, "F16": np.float16, "F64": np.float64}


def load_safetensors(path: Path) -> dict[str, np.ndarray]:
    """Read a .safetensors file: 8-byte header length, a JSON header, then the raw tensor bytes."""
    data = Path(path).read_bytes()
    (header_len,) = struct.unpack("<Q", data[:8])
    header = json.loads(data[8 : 8 + header_len])
    body = data[8 + header_len :]
    tensors = {}
    for name, info in header.items():
        if name == "__metadata__":
            continue
        start, end = info["data_offsets"]
        array = np.frombuffer(body[start:end], dtype=_DTYPES[info["dtype"]]).reshape(info["shape"])
        tensors[name] = array.astype(np.float32)
    return tensors


_erf = np.vectorize(math.erf, otypes=[np.float64])


def gelu(x: np.ndarray) -> np.ndarray:
    """GELU as in torch.nn.GELU(): x * Phi(x), Phi = standard normal CDF."""
    return (0.5 * x * (1.0 + _erf(x / math.sqrt(2.0)))).astype(np.float32)


def layer_norm(x: np.ndarray, weight: np.ndarray, bias: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    mean = x.mean(axis=-1, keepdims=True)
    var = x.var(axis=-1, keepdims=True)
    return (x - mean) / np.sqrt(var + eps) * weight + bias


class TrainedHead:
    """One trained model: its labels, its settings from head.json and its weights."""

    def __init__(self, folder: Path):
        folder = Path(folder)
        self.config = json.loads((folder / "head.json").read_text())
        self.weights = load_safetensors(folder / "model.safetensors")
        self.labels: list[dict] = self.config["labels"]  # [{"code": "cs.CV", "name": "Computer Vision ..."}]
        self.hidden_sizes: list[int] = self.config["hidden_sizes"]
        self.threshold: float = float(self.config["threshold"])  # chosen on the validation split
        self.temperature: float = float(self.config["temperature"])  # calibration, fitted on validation
        final = f"layers.{4 * len(self.hidden_sizes)}.weight"
        if self.weights[final].shape[0] != len(self.labels):
            raise ValueError(
                f"{folder}: {self.weights[final].shape[0]} outputs for {len(self.labels)} labels"
            )

    def logits(self, embeddings: np.ndarray) -> np.ndarray:
        """embeddings: (n, 384) L2-normalised bge-small vectors -> (n, number of labels) logits."""
        x = np.asarray(embeddings, dtype=np.float32)
        w = self.weights
        for block in range(len(self.hidden_sizes)):
            # PyTorch Sequential indices: each block is Linear, LayerNorm, GELU, Dropout (training/model.py).
            linear, norm = 4 * block, 4 * block + 1
            x = x @ w[f"layers.{linear}.weight"].T + w[f"layers.{linear}.bias"]
            x = layer_norm(x, w[f"layers.{norm}.weight"], w[f"layers.{norm}.bias"])
            x = gelu(x)
        last = 4 * len(self.hidden_sizes)
        return x @ w[f"layers.{last}.weight"].T + w[f"layers.{last}.bias"]

    def probabilities(self, embeddings: np.ndarray) -> np.ndarray:
        z = self.logits(embeddings) / self.temperature
        return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))  # clip: avoids overflow in exp

    def top_k(self, embedding: np.ndarray, k: int) -> list[dict]:
        """The k most likely labels for one embedding, highest first. As in evaluation, the top label always
        counts as predicted; the others only when their probability reaches the threshold."""
        probs = self.probabilities(embedding[None, :])[0]
        order = np.argsort(-probs)[:k]
        return [
            {
                "code": self.labels[i]["code"],
                "name": self.labels[i].get("name", self.labels[i]["code"]),
                "probability": round(float(probs[i]), 4),
                "above_threshold": bool(rank == 0 or probs[i] >= self.threshold),
            }
            for rank, i in enumerate(order)
        ]
