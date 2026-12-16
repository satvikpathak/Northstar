"""Sentence encoders. The default runs BAAI/bge-small-en-v1.5 locally on CPU via fastembed (ONNX Runtime).

``get_encoder()`` returns a process-wide singleton; the model loads on first use. Vectors are float32 and
L2-normalised, so cosine similarity is a dot product.

Called by: every app.ml module that embeds text, app.agents.tools.evidence, app.trained_models.service (shared
    encoder), app.api.insights.
Calls: fastembed (ONNX), app.ml.settings.
"""

from __future__ import annotations

import hashlib
import logging
import math
import threading
from collections import Counter
from typing import Protocol

import numpy as np

from app.ml.settings import MLSettings, get_ml_settings
from app.ml.text import tokenize

log = logging.getLogger(__name__)


class Encoder(Protocol):
    name: str
    dim: int

    def encode(self, texts: list[str]) -> np.ndarray:
        """Return an (n, dim) float32 array of unit vectors."""
        ...


def estimate_tokens(text: str) -> int:
    """Upper-bound guess of WordPiece tokens when the encoder has no tokenizer: 1.6 per word + [CLS]/[SEP]."""
    return 2 + math.ceil(1.6 * len(text.split()))


def token_counter(encoder: object):
    """The encoder's exact token counter when it has one, else the conservative estimate."""
    return getattr(encoder, "count_tokens", None) or estimate_tokens


_slots: threading.BoundedSemaphore | None = None
_slots_lock = threading.Lock()


def model_slot() -> threading.BoundedSemaphore:
    """Process-wide cap on concurrent model calls (ML_WORKERS), whichever thread makes them: the ML pool,
    a request thread or a background task."""
    global _slots
    if _slots is None:
        with _slots_lock:
            if _slots is None:
                _slots = threading.BoundedSemaphore(max(1, int(get_ml_settings().workers)))
    return _slots


def _normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (matrix / norms).astype(np.float32)


class FastEmbedEncoder:
    """BAAI/bge-small-en-v1.5 (MIT licence; 384 dimensions) through fastembed's ONNX export."""

    dim = 384

    def __init__(
        self,
        model: str,
        cache_dir: str | None = None,
        threads: int | None = None,
        batch_size: int = 32,
    ):
        self.name = model
        self._cache_dir = cache_dir
        self._threads = threads
        self._batch_size = batch_size
        self._model = None
        self._tokenizer = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from fastembed import TextEmbedding

                    kwargs = {"cache_dir": self._cache_dir, "threads": self._threads}
                    try:  # the Docker image ships the model: load it from disk only
                        self._model = TextEmbedding(self.name, local_files_only=True, **kwargs)
                    except Exception as exc:
                        if not get_ml_settings().allow_model_download:
                            raise RuntimeError(
                                f"Embedding model {self.name} is not available locally "
                                f"(cache_dir={self._cache_dir!r}) and ML_ALLOW_MODEL_DOWNLOAD is off: {exc}"
                            ) from exc
                        log.warning("Model %s not cached (%s); downloading (dev setting)", self.name, exc)
                        self._model = TextEmbedding(self.name, **kwargs)
                    self.dim = int(self._model.embedding_size)
        return self._model

    def warm(self) -> None:
        """Load the model and tokenizer and run one tiny batch (start-up warm-up)."""
        self.count_tokens("warm up")
        self.encode(["warm up"])

    def count_tokens(self, text: str) -> int:
        """Exact token count with the model's own tokenizer (special tokens included, no truncation)."""
        if self._tokenizer is None:
            from tokenizers import Tokenizer

            inner = self._load().model
            tokenizer = getattr(inner, "tokenizer", None)
            if tokenizer is None:
                inner.load_onnx_model()
                tokenizer = inner.tokenizer
            copy = Tokenizer.from_str(tokenizer.to_str())  # a copy: the model's own one must keep truncating
            copy.no_truncation()
            copy.no_padding()
            self._tokenizer = copy
        return len(self._tokenizer.encode(text).ids)

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        with model_slot():
            model = self._load()
            vectors = np.array(list(model.embed(texts, batch_size=self._batch_size)), dtype=np.float32)
        return _normalise(vectors)


class HashEncoder:
    """Deterministic feature hashing of word unigrams and bigrams (sublinear tf). No model, no download.

    A lexical baseline, used by the test suite (fast and reproducible) and reported in the evals so the
    neural model's gain over pure word overlap is visible.
    """

    name = "hash-384"

    def __init__(self, dim: int = 384):
        self.dim = dim

    def _bucket(self, feature: str) -> tuple[int, float]:
        digest = hashlib.md5(feature.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "little") % self.dim
        sign = 1.0 if digest[4] & 1 else -1.0
        return index, sign

    def encode(self, texts: list[str]) -> np.ndarray:
        matrix = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            tokens = tokenize(text)
            features = Counter(tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:], strict=False)])
            for feature, count in features.items():
                index, sign = self._bucket(feature)
                matrix[row, index] += sign * (1 + math.log(count))
        return _normalise(matrix)


_instance: Encoder | None = None
_instance_key: tuple[str, str] | None = None
_instance_lock = threading.Lock()


def build_encoder(settings: MLSettings) -> Encoder:
    """The encoder ML_ENCODER names: the local ONNX model, or the hashing encoder for tests."""
    if settings.encoder == "hash":
        return HashEncoder()
    if settings.encoder == "fastembed":
        return FastEmbedEncoder(
            settings.embed_model, settings.embed_cache_dir, settings.embed_threads, settings.embed_batch_size
        )
    raise ValueError(f"Unknown ML_ENCODER {settings.encoder!r} (use fastembed or hash)")


def get_encoder() -> Encoder:
    """The process-wide encoder (rebuilt only if ML_ENCODER / ML_EMBED_MODEL change, e.g. in tests)."""
    global _instance, _instance_key
    settings = get_ml_settings()
    key = (settings.encoder, settings.embed_model)
    if _instance is None or _instance_key != key:
        with _instance_lock:
            if _instance is None or _instance_key != key:
                _instance = build_encoder(settings)
                _instance_key = key
    return _instance


def set_encoder(encoder: Encoder | None) -> None:
    """Override the singleton (tests). ``None`` resets to the configured encoder."""
    global _instance, _instance_key
    _instance = encoder
    settings = get_ml_settings()
    _instance_key = (settings.encoder, settings.embed_model) if encoder is not None else None
