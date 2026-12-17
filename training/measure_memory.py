"""Measure the API process memory that the trained models add (run inside the backend image).

Prints resident memory (VmRSS) after importing the app, after loading the trained models, after the first
prediction of each model (this loads the bge-small encoder), after 100 more predictions, after reading every
page of the memory-mapped word weights (worst case), and the peak (VmHWM).

Example:
    docker run --rm -e TRAINED_MODELS_DIR=/opt/trained -v $PWD/training/artifacts:/opt/trained:ro \
        -v $PWD/training/measure_memory.py:/m.py:ro projectpilot-api:dev python /m.py
"""

from __future__ import annotations

import json
import time


def mib(field: str) -> float:
    for line in open("/proc/self/status"):
        if line.startswith(field + ":"):
            return round(int(line.split()[1]) / 1024, 1)
    return float("nan")


def main() -> None:
    out = {}
    import app.main  # noqa: F401 - the whole API, as the server imports it

    out["after_app_import"] = mib("VmRSS")
    from app.trained_models.service import get_trained_models

    models = get_trained_models()
    out["after_loading_heads"] = mib("VmRSS")
    text = (
        "Crop disease detection from leaf images with a phone app for farmers, using plant disease datasets."
    )
    for name in ("research_area", "task_types"):
        models.classify(name, text, 5)
    out["after_first_predictions"] = mib("VmRSS")
    words = text.split()
    t0 = time.perf_counter()
    for i in range(100):
        sample = " ".join(words[i % 7 :] + ["graph neural networks for molecules", f"variant {i}"])
        for name in ("research_area", "task_types"):
            models.classify(name, sample, 5)
    out["ms_per_prediction_pair"] = round((time.perf_counter() - t0) * 10, 1)
    out["after_100_more"] = mib("VmRSS")
    # worst case: every page of the memory-mapped int8 word weights read once (a long-running server that has
    # seen every vocabulary term); the kernel may drop these file pages again under memory pressure
    for head in models.heads.values():
        if getattr(head, "wide_q", None) is not None:
            int(head.wide_q.sum(dtype="int64"))
    out["after_touching_all_word_weights"] = mib("VmRSS")
    out["peak_VmHWM"] = mib("VmHWM")
    out["status"] = models.status()
    print(json.dumps(out))


if __name__ == "__main__":
    main()
