"""Load the trained models once and answer "which research areas / task types fit this text?".

Where the weights come from (first match wins):
  1. TRAINED_MODELS_DIR, if set;
  2. /opt/trained (the Docker image copies training/artifacts there at build time; compose mounts it);
  3. training/artifacts in a repository checkout (local development).
Each model has its own sub-folder with head.json + model.safetensors (+ summary.json for the Evaluation page;
+ the TF-IDF vocabulary and int8 word weights for wide & deep models, see head.py).

If a model's files are missing or the embedding model cannot load, that model is reported as unavailable
(logged once) and the feature is hidden; nothing else in the API is affected.

Called by: app.api.trained_models (/api/ml/...) and app.agents.tools.classify.
Calls: app.trained_models.head, app.ml.encoder (shared encoder), app.config.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.config import Settings, get_settings
from app.trained_models.head import TrainedHead

log = logging.getLogger(__name__)

MODEL_NAMES = ("research_area", "task_types")
EMBED_MODEL = "BAAI/bge-small-en-v1.5"  # the encoder both heads were trained on
REPO_ARTIFACTS = Path(__file__).resolve().parents[3] / "training" / "artifacts"

Encoder = Callable[[list[str]], np.ndarray]


# Settings: trained_models_* in app/config.py (env TRAINED_MODELS_DIR, TRAINED_MODELS_EMBED_CACHE_DIR, ...).


def find_models_dir(settings: Settings) -> Path | None:
    """TRAINED_MODELS_DIR if set; else /opt/trained (Docker image), then training/artifacts (a checkout)."""
    folder_setting = settings.trained_models_dir
    candidates = [Path(folder_setting)] if folder_setting else [Path("/opt/trained"), REPO_ARTIFACTS]
    for folder in candidates:
        if any((folder / name / "head.json").exists() for name in MODEL_NAMES):
            return folder
    return None


def default_encoder(settings: Settings) -> Encoder:
    """bge-small-en-v1.5, L2-normalised: reuse the shared ML encoder when it is that model, else load it."""
    try:
        from app.ml.encoder import get_encoder  # the shared encoder of the ML layer, when present

        shared = get_encoder()
        if getattr(shared, "name", None) == EMBED_MODEL:
            return shared.encode
    except ImportError:
        pass
    from fastembed import TextEmbedding

    model = TextEmbedding(EMBED_MODEL, cache_dir=settings.trained_models_embed_cache_dir)

    def encode(texts: list[str]) -> np.ndarray:
        vectors = np.array(list(model.embed(texts)), dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms == 0, 1.0, norms)

    return encode


class TrainedModels:
    def __init__(self, folder: Path | None, encoder: Encoder | None = None, settings: Settings | None = None):
        self.folder = folder
        self.heads: dict[str, TrainedHead] = {}
        self.problems: dict[str, str] = {}
        self.encoder_problem: str | None = None
        self._encoder = encoder
        self._settings = settings or get_settings()
        self._lock = threading.Lock()
        for name in MODEL_NAMES:
            if folder is None or not (folder / name / "head.json").exists():
                self.problems[name] = "weights not found"
                continue
            try:
                self.heads[name] = TrainedHead(folder / name)
                # Optional override of the threshold saved in head.json (trained_models_threshold_<name>).
                override = getattr(self._settings, f"trained_models_threshold_{name}", None)
                if override is not None:
                    self.heads[name].threshold = float(override)
            except Exception as exc:  # noqa: BLE001 - a broken file must not take the API down
                # The reason only (it reaches every user); the details, with file paths, go to the log.
                log.warning("Loading trained model %s failed: %s", name, exc)
                self.problems[name] = f"could not load: {type(exc).__name__}"
        for name, problem in self.problems.items():
            log.warning("Trained model %s is unavailable (%s); the feature is hidden", name, problem)

    def available(self, name: str) -> bool:
        return name in self.heads and self.encoder_problem is None

    def encode(self, texts: list[str]) -> np.ndarray:
        if self._encoder is None:
            with self._lock:
                if self._encoder is None:
                    if self.encoder_problem is not None:
                        raise RuntimeError(self.encoder_problem)
                    try:
                        self._encoder = default_encoder(self._settings)
                    except Exception as exc:  # e.g. no network to fetch the model: stop retrying
                        self.encoder_problem = f"embedding model failed to load: {type(exc).__name__}"
                        log.warning("Trained models disabled: %s", self.encoder_problem)
                        raise
        return self._encoder(texts)

    def classify(self, name: str, text: str, top_k: int | None = None) -> dict:
        head = self.heads[name]
        top_k = self._settings.trained_models_top_k if top_k is None else top_k
        embedding = self.encode([text])[0]
        return {
            "model": name,
            "labels": head.top_k(embedding, top_k, text),
            "threshold": head.threshold,
            "run": head.config.get("run_dir"),
        }

    def summary(self, name: str) -> dict | None:
        """Training curves and test metrics written by training/export_summary.py (for the UI)."""
        if self.folder is None or not (self.folder / name / "summary.json").exists():
            return None
        try:
            return json.loads((self.folder / name / "summary.json").read_text())
        except (OSError, ValueError):
            log.warning("Unreadable summary.json for trained model %s", name)
            return None

    def status(self) -> dict:
        return {
            name: {
                "available": self.available(name),
                "problem": self.problems.get(name) or (self.encoder_problem if name in self.heads else None),
            }
            for name in MODEL_NAMES
        }


_instance: TrainedModels | None = None
_instance_lock = threading.Lock()


def get_trained_models() -> TrainedModels:
    """The process-wide instance; weights load on first use."""
    global _instance
    if _instance is None:
        with _instance_lock:
            if _instance is None:
                settings = get_settings()
                _instance = TrainedModels(find_models_dir(settings), settings=settings)
    return _instance


def set_trained_models(models: TrainedModels | None) -> None:
    """Replace the instance (tests); None reloads from disk on next use."""
    global _instance
    _instance = models
