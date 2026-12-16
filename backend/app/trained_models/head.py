"""Run a trained classifier head with numpy, layer by layer, exactly as training/model.py defines it.

The training script saves the PyTorch weights as model.safetensors and the settings inference needs
(hidden sizes, labels, decision threshold, temperature) as head.json. For hidden_sizes [h1, h2] the saved
layers are:

    layers.0  Linear(384 -> h1)     layers.1  LayerNorm(h1)    (layers.2 GELU, layers.3 Dropout: no weights)
    layers.4  Linear(h1 -> h2)      layers.5  LayerNorm(h2)    (layers.6 GELU, layers.7 Dropout)
    layers.8  Linear(h2 -> labels)

Dropout does nothing at inference time, so it is skipped. Probabilities are sigmoid(logits / temperature).

Wide & deep models (head.json has a "wide" entry) add a linear layer on the TF-IDF word features of the text
(tfidf.py): logits = MLP(embedding) + sum over the text's terms of (TF-IDF value x the term's weight row).
The term weights are stored as int8 with one float scale per term (wide_int8.npy, wide_scale.npy) to keep
the files small, and are memory-mapped, so only the rows of terms that occur in a text are read.

Called by: app.trained_models.service.
Calls: numpy and app.trained_models.tfidf (no PyTorch at run time).
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np

from app.trained_models.tfidf import TfidfWords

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
        self.words: TfidfWords | None = None  # wide part (wide & deep models only)
        if "wide" in self.config:
            self.words = TfidfWords(folder)
            self.wide_q = np.load(folder / "wide_int8.npy", mmap_mode="r")  # (vocabulary, labels) int8
            self.wide_scale = np.load(folder / "wide_scale.npy")  # (vocabulary,) float32
            if self.wide_q.shape != (len(self.words.hashes), len(self.labels)):
                raise ValueError(f"{folder}: wide weights {self.wide_q.shape} do not fit vocabulary/labels")

    def wide_logits(self, text: str) -> np.ndarray:
        """Sum of (TF-IDF value x weight row) over the known terms of the text."""
        ids, values = self.words.vector(text)
        if len(ids) == 0:
            return np.zeros(len(self.labels), dtype=np.float32)
        rows = np.asarray(self.wide_q[ids], dtype=np.float32)  # int8 rows of only these terms
        weight = self.wide_scale[ids] * values  # undo the int8 scaling and apply the TF-IDF value
        return (rows * weight[:, None]).sum(axis=0)

    def logits(self, embeddings: np.ndarray, texts: list[str] | None = None) -> np.ndarray:
        """embeddings: (n, 384) L2-normalised bge-small vectors (+ the n texts for wide & deep models)
        -> (n, number of labels) logits."""
        x = np.asarray(embeddings, dtype=np.float32)
        w = self.weights
        for block in range(len(self.hidden_sizes)):
            # PyTorch Sequential indices: each block is Linear, LayerNorm, GELU, Dropout (training/model.py).
            linear, norm = 4 * block, 4 * block + 1
            x = x @ w[f"layers.{linear}.weight"].T + w[f"layers.{linear}.bias"]
            x = layer_norm(x, w[f"layers.{norm}.weight"], w[f"layers.{norm}.bias"])
            x = gelu(x)
        last = 4 * len(self.hidden_sizes)
        out = x @ w[f"layers.{last}.weight"].T + w[f"layers.{last}.bias"]
        if self.words is not None:
            if texts is None or len(texts) != len(out):
                raise ValueError("a wide & deep model needs the text of every embedding")
            out = out + np.stack([self.wide_logits(t) for t in texts])
        return out

    def probabilities(self, embeddings: np.ndarray, texts: list[str] | None = None) -> np.ndarray:
        z = self.logits(embeddings, texts) / self.temperature
        return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))  # clip: avoids overflow in exp

    def top_k(self, embedding: np.ndarray, k: int, text: str | None = None) -> list[dict]:
        """The k most likely labels for one text, highest first. As in evaluation, the top label always
        counts as predicted; the others only when their probability reaches the threshold."""
        probs = self.probabilities(embedding[None, :], None if text is None else [text])[0]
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
