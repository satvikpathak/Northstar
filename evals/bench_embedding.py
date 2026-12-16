"""Measure the embedding model's hosting footprint: load time, memory, throughput and query latency.

    docker run --rm --cpus=2 -e ML_EMBED_THREADS=2 -v "$PWD":/repo -w /repo projectpilot-api:dev \
        python evals/bench_embedding.py

Writes evals/results/bench_<cpus>cpu.json. Memory is the process resident set size (VmRSS / VmHWM).
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def rss_mb(field: str = "VmRSS") -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(field + ":"):
            return round(int(line.split()[1]) / 1024, 1)
    return float("nan")


def main() -> None:
    base = rss_mb()
    from app.ml.encoder import FastEmbedEncoder
    from app.ml.settings import get_ml_settings

    s = get_ml_settings()
    enc = FastEmbedEncoder(s.embed_model, s.embed_cache_dir, s.embed_threads, s.embed_batch_size)
    after_import = rss_mb()
    t = time.perf_counter()
    enc.encode(["warm up"])
    load_s = time.perf_counter() - t
    after_load = rss_mb()

    gold = json.loads((ROOT / "evals" / "gold" / "reranker.json").read_text())
    passages = [f"{c['title']}. {c.get('text') or ''}" for i in gold["ideas"] for c in i["candidates"]]
    passages = (passages * 3)[:256]
    words = statistics.mean(len(p.split()) for p in passages)
    runs = []
    for _ in range(3):
        t = time.perf_counter()
        enc.encode(passages)
        runs.append(time.perf_counter() - t)
    best = min(runs)
    queries = [i["idea"] for i in gold["ideas"]] * 5
    lat = []
    for q in queries:
        t = time.perf_counter()
        enc.encode([q])
        lat.append((time.perf_counter() - t) * 1000)
    lat.sort()
    cpus = os.environ.get("BENCH_CPUS", str(os.cpu_count()))
    result = {
        "model": s.embed_model,
        "cpus_available": cpus,
        "onnx_threads": s.embed_threads,
        "load_seconds": round(load_s, 2),
        "rss_mb": {
            "python_baseline": base,
            "after_import": after_import,
            "after_model_load": after_load,
            "peak_after_batch": rss_mb("VmHWM"),
        },
        "batch": {
            "passages": len(passages),
            "mean_words": round(words, 1),
            "best_seconds": round(best, 3),
            "passages_per_second": round(len(passages) / best, 1),
        },
        "single_query_ms": {
            "p50": round(lat[len(lat) // 2], 1),
            "p95": round(lat[int(len(lat) * 0.95) - 1], 1),
        },
        "model_files_mb": round(
            sum(f.stat().st_size for f in Path(s.embed_cache_dir or "/opt/models").rglob("*") if f.is_file())
            / 2**20,
            1,
        ),
    }
    out = ROOT / "evals" / "results" / f"bench_{cpus}cpu.json"
    out.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
