"""Embed a text column with BAAI/bge-small-en-v1.5 (fastembed ONNX, CPU) into float32 .npy shards.

The same model and the same L2 normalisation as the backend encoder (backend/app/ml/encoder.py), so a head
trained on these vectors works on vectors the backend computes at request time. Resumable: finished shards
are skipped. Throughput is logged to <out>/embed_log.jsonl.

Example:
    python training/embed.py --input ~/data/projectpilot/processed/arxiv/train.parquet \
        --out ~/data/projectpilot/emb/arxiv/train --threads 8 --parallel 4 --shard-size 50000
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

MODEL = "BAAI/bge-small-en-v1.5"


def l2_normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (matrix / norms).astype(np.float32)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--column", default="text")
    ap.add_argument("--threads", type=int, default=8, help="ONNX Runtime threads per worker")
    ap.add_argument("--parallel", type=int, default=4, help="fastembed data-parallel worker processes")
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--shard-size", type=int, default=50000)
    ap.add_argument("--limit", type=int, default=0, help="embed only the first N rows (benchmarks)")
    ap.add_argument("--cache-dir", default=os.environ.get("FASTEMBED_CACHE_PATH"))
    args = ap.parse_args()

    from fastembed import TextEmbedding

    texts = pq.read_table(args.input, columns=[args.column]).column(args.column).to_pylist()
    if args.limit:
        texts = texts[: args.limit]
    args.out.mkdir(parents=True, exist_ok=True)
    model = TextEmbedding(MODEL, cache_dir=args.cache_dir, threads=args.threads, local_files_only=True)
    log_path = args.out / "embed_log.jsonl"
    n_shards = (len(texts) + args.shard_size - 1) // args.shard_size
    # Resuming is only safe for the exact same texts in the same order: fingerprint them and refuse otherwise.
    hasher = hashlib.sha256()
    for text in texts:  # one text at a time, so a 1M-row split is not copied into one huge string
        hasher.update(text.encode() + b"\x00")
    digest = hasher.hexdigest()
    fingerprint = {"model": MODEL, "rows": len(texts), "shard_size": args.shard_size, "texts_sha256": digest}
    fp_path = args.out / "inputs.json"
    has_shards = any(args.out.glob("shard_*.npy"))
    if has_shards and (not fp_path.exists() or json.loads(fp_path.read_text()) != fingerprint):
        raise SystemExit(f"{args.out} holds shards from different input; delete it and run again")
    fp_path.write_text(json.dumps(fingerprint, indent=1))
    total_t, total_n = 0.0, 0
    for s in range(n_shards):
        path = args.out / f"shard_{s:04d}.npy"
        if path.exists():
            continue
        chunk = texts[s * args.shard_size : (s + 1) * args.shard_size]
        t0 = time.perf_counter()
        # Length-sorted batches cut padding (batches pad to their longest text); order is restored after.
        order = np.argsort([len(t) for t in chunk], kind="stable")
        ordered = [chunk[i] for i in order]
        sorted_vecs = np.asarray(
            list(model.embed(ordered, batch_size=args.batch_size, parallel=args.parallel or None)),
            dtype=np.float32,
        )
        vecs = np.empty_like(sorted_vecs)
        vecs[order] = sorted_vecs
        dt = time.perf_counter() - t0
        vecs = l2_normalise(vecs)
        np.save(path.with_suffix(".tmp.npy"), vecs)
        os.replace(path.with_suffix(".tmp.npy"), path)
        total_t += dt
        total_n += len(chunk)
        rec = {
            "shard": s,
            "rows": len(chunk),
            "seconds": round(dt, 2),
            "docs_per_s": round(len(chunk) / dt, 1),
            "threads": args.threads,
            "parallel": args.parallel,
            "batch_size": args.batch_size,
            "length_sorted": True,
            "cpu": platform.processor() or platform.machine(),
            "cpus_visible": os.cpu_count(),
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        with log_path.open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)
    meta = {
        "model": MODEL,
        "dim": 384,
        "normalised": "l2",
        "rows": len(texts),
        "shards": n_shards,
        "shard_size": args.shard_size,
        "input": str(args.input),
        "column": args.column,
        "texts_sha256": digest,
    }
    (args.out / "meta.json").write_text(json.dumps(meta, indent=1))
    if total_n:
        print(f"embedded {total_n} rows in {total_t:.1f}s = {total_n / total_t:.1f} docs/s")


if __name__ == "__main__":
    main()
