"""Load the embedding model once, in a background thread, when the API starts.

On a small host the model takes seconds to load (14 s measured at 0.1 CPU), so start-up must not wait for it
and requests must not each trigger the load. ``start_warmup`` begins loading; until it finishes, request
paths wait briefly (``ML_MODEL_WAIT_SECONDS``) and then fall back: evidence search ranks by BM25 only and
says so, priors are left out with a flag, insights answer 503 "still loading". Background tasks wait longer.

If warm-up was never started (scripts, the eval harness, unit tests that do not run the app), the model is
loaded lazily on first use as before.
"""

from __future__ import annotations

import logging
import threading

from app.ml.encoder import get_encoder

log = logging.getLogger(__name__)

_ready = threading.Event()
_started = False
_error: str | None = None
_lock = threading.Lock()


def _warm() -> None:
    global _error
    try:
        encoder = get_encoder()
        warm = getattr(encoder, "warm", None)
        if warm is not None:
            warm()
        log.info("Embedding model %s ready", encoder.name)
    except Exception as exc:  # noqa: BLE001 - reported through model_status(); requests fall back
        _error = str(exc)
        log.exception("Embedding model failed to load")
    finally:
        _ready.set()


def start_warmup() -> None:
    """Start loading the model in a daemon thread (once per process)."""
    global _started
    with _lock:
        if _started:
            return
        _started = True
    threading.Thread(target=_warm, name="ml-warmup", daemon=True).start()


def model_status() -> str:
    """ready, loading or failed."""
    if not _started:
        return "ready"  # lazy loading on first use
    if not _ready.is_set():
        return "loading"
    return "failed" if _error else "ready"


def wait_for_model(timeout: float) -> bool:
    """Wait up to ``timeout`` seconds for the warm-up; True when the model can be used now."""
    if _started:
        _ready.wait(max(timeout, 0))
    return model_status() == "ready"


def run_when_ready(fn, /, *args, detach: bool = False):
    """Run a background task's work now when the model is ready (and ``detach`` is off); otherwise in a
    daemon thread of its own that waits for the model.

    FastAPI runs BackgroundTasks before it closes the request's database session, so a task that waits for
    the model, or embeds a long upload, must not run there: it would keep that connection checked out.
    """
    if not detach and model_status() == "ready":
        return fn(*args)
    threading.Thread(target=fn, args=args, name=f"ml-{fn.__name__}", daemon=True).start()
    return None


def reset_warmup() -> None:
    """Forget the warm-up state (tests)."""
    global _started, _error
    with _lock:
        _started, _error = False, None
        _ready.clear()
