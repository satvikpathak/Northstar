# ProjectPilot ML evaluation

Generated 2026-12-16 11:07 UTC with `BAAI/bge-small-en-v1.5` (commit 8a64b28). Produced by `evals/run_evals.py`; do not edit by hand.

## Reranker (8 ideas, 125 real candidates: {'relevant': 68, 'partly': 47, 'not_relevant': 10})

| Method | nDCG@5 | Recall@5 | Precision@5 |
|---|---|---|---|
| random | 0.6646 | 0.3214 | 0.5371 |
| popularity_only | 0.6357 | 0.2861 | 0.5 |
| metadata_prior_only | 0.6012 | 0.2354 | 0.4 |
| bm25_only | 0.8649 | 0.4854 | 0.8 |
| hash_embeddings_only | 0.8425 | 0.4483 | 0.75 |
| bge_embeddings_only | 0.9397 | 0.5306 | 0.875 |
| hybrid_hash_encoder | 0.8083 | 0.4465 | 0.725 |
| hybrid_bge | 0.9615 | 0.5601 | 0.925 |

Leave-one-idea-out weight selection: nDCG@5 0.9596.

Default weights {'semantic': 0.8, 'bm25': 0.1, 'prior': 0.1}; rank 1 of 66 in the in-sample weight sweep (best: {'weights': {'semantic': 0.8, 'bm25': 0.1, 'prior': 0.1}, 'ndcg@5': 0.9615}).

## Evidence retrieval (synthetic reports)

| Chunking | Queries | Chance R@1 | BM25 R@1 | Emb R@1 | Hybrid R@1 | Chance R@3 | BM25 R@3 | Emb R@3 | Hybrid R@3 |
|---|---|---|---|---|---|---|---|---|---|
| production_300w (1.5 chunks/report) | 25 | 0.72 | 1.0 | 0.72 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| fine_60w (6.6667 chunks/report) | 25 | 0.2009 | 0.48 | 0.6 | 0.52 | 0.5424 | 0.96 | 0.88 | 0.96 |

## Checklist pre-classifier (36 labels: {'likely_met': 15, 'unclear': 10, 'likely_missing': 11})

| Variant (leave-one-submission-out) | Accuracy | Macro-F1 |
|---|---|---|
| majority class (likely_met) | 0.4167 | 0.1961 |
| signal (similarity + coverage) | 0.6389 | 0.6255 |
| similarity only | 0.6111 | 0.574 |
| keyword coverage only | 0.6944 | 0.6919 |

## Novelty calibration

On-topic closeness {'min': 0.7752, 'mean': 0.8374, 'max': 0.9129}, off-topic {'min': 0.6461, 'mean': 0.6939, 'max': 0.7463}, AUC 1.0, band accuracy 1.0 (in-sample) with thresholds {'low_at': 0.77, 'high_below': 0.75}.

## Similar projects

120 pairs, 5 duplicates: AUC 0.9983, precision 1.0, recall 0.8 at threshold 0.78 (duplicates {'min': 0.7626, 'max': 0.9184}, non-duplicates {'max': 0.7716, 'mean': 0.6206}).

## LLM reviewer agreement

ANTHROPIC_API_KEY is not set, so the LLM reviewer was not run. Set it and rerun to measure LLM-vs-gold and LLM-vs-prior agreement.
