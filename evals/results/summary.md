# ProjectPilot ML evaluation

Generated 2026-12-16 13:29 UTC with `BAAI/bge-small-en-v1.5` (commit ba712b7). Produced by `evals/run_evals.py`; do not edit by hand.

## Reranker (8 ideas, 156 real candidates: {'relevant': 68, 'partly': 47, 'not_relevant': 41})

| Method | nDCG@5 | Recall@5 | Precision@5 |
|---|---|---|---|
| random | 0.5207 | 0.2497 | 0.4179 |
| popularity_only | 0.589 | 0.2861 | 0.5 |
| metadata_prior_only | 0.4887 | 0.2215 | 0.375 |
| bm25_only | 0.8065 | 0.434 | 0.725 |
| hash_embeddings_only | 0.7818 | 0.4188 | 0.7 |
| bge_embeddings_only | 0.886 | 0.4903 | 0.8 |
| hybrid_hash_encoder | 0.7894 | 0.434 | 0.725 |
| hybrid_bge (default weights, in-sample) | 0.9417 | 0.5444 | 0.9 |

- Held-out estimate (leave-one-idea-out weight selection): **nDCG@5 0.9223**.
- Default weights {'semantic': 0.7, 'bm25': 0.2, 'prior': 0.1} were chosen from the in-sample sweep on this gold set; they rank 1 of 66 there (best: {'weights': {'semantic': 0.7, 'bm25': 0.2, 'prior': 0.1}, 'ndcg@5': 0.9417}).
- A-priori weights {'semantic': 0.6, 'bm25': 0.25, 'prior': 0.15} (before calibration): nDCG@5 0.8953 on the same set.

## Evidence retrieval (synthetic reports)

| Chunk size | Chunks/report | Queries | Chance R@1 | BM25 R@1 | Emb R@1 | Hybrid R@1 | Chance R@3 | BM25 R@3 | Emb R@3 | Hybrid R@3 |
|---|---|---|---|---|---|---|---|---|---|---|
| 60w | 6.6667 | 25 | 0.2009 | 0.48 | 0.6 | 0.52 | 0.5424 | 0.96 | 0.88 | 0.96 |
| 100w | 3.8333 | 25 | 0.3047 | 0.72 | 0.64 | 0.72 | 0.774 | 1.0 | 0.96 | 1.0 |
| 150w (production) | 2.5 | 25 | 0.46 | 0.92 | 0.76 | 0.88 | 1.0 | 1.0 | 1.0 | 1.0 |
| 200w | 2.1667 | 25 | 0.4867 | 0.84 | 0.56 | 0.84 | 1.0 | 1.0 | 1.0 | 1.0 |
| 300w | 1.5 | 25 | 0.72 | 1.0 | 0.72 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

Synthetic gold: 6 short reports (213-396 words) written by the project team, 25 queries. At 300 words most reports are 1-2 chunks, so retrieval is near-trivial and chance is high; smaller chunks are the real test. BM25 alone matches or beats the hybrid on several sizes; the numbers do not show that embeddings add retrieval quality on this set.

## Checklist pre-classifier (36 labels: {'likely_met': 15, 'unclear': 10, 'likely_missing': 11})

| Variant (leave-one-report-out) | Accuracy | Macro-F1 |
|---|---|---|
| majority class (likely_met) | 0.4167 | 0.1961 |
| combined (similarity + coverage) | 0.6389 | 0.6301 |
| similarity only | 0.4722 | 0.4652 |
| keyword coverage only | 0.6944 | 0.6919 |
| variant chosen inside each fold (nested) | 0.6667 | 0.6524 |

Shipped: `coverage` with thresholds {'variant': 'coverage', 'prior_met_at': 0.3, 'prior_missing_below': 0.16}. Variant and thresholds chosen without the held-out report: the honest estimate of 'pick the best variant, then deploy it'. 36 labels: one label moves accuracy by 2.8 points.

## Novelty calibration (within field: {'near_duplicate': 45, 'same_field_different': 90})

Closeness to near-duplicate work {'min': 0.7437, 'mean': 0.8492, 'max': 0.9009}, to same-field different-task work {'min': 0.6971, 'mean': 0.755, 'max': 0.8202}. Idea-level AUC 0.9375, paper-level AUC (mean over ideas) 0.971. One cut fitted leave-one-idea-out: accuracy 0.8125 (cuts [0.8245, 0.8245, 0.8245, 0.8245, 0.8202, 0.8245, 0.83, 0.8245]). Configured thresholds {'low_at': 0.825, 'high_below': 0.74} give {'near_duplicate': {'Low': 7, 'Medium': 1, 'High': 0}, 'same_field_different': {'Low': 0, 'Medium': 4, 'High': 4}}.

Cross-topic sanity check (other ideas' papers): AUC 1.0, band accuracy 0.6875.

## Similar projects

120 pairs, 5 duplicates: AUC 0.9983, precision 1.0, recall 0.8 at threshold 0.78 (duplicates {'min': 0.7626, 'max': 0.9184}, non-duplicates {'max': 0.7716, 'mean': 0.6206}). The threshold was set just above the most similar different-project pair measured here (in-sample); the two distributions overlap, so one duplicate falls below it.

## LLM reviewer agreement

ANTHROPIC_API_KEY is not set, so the LLM reviewer was not run (estimated $5.46 for both conditions).
