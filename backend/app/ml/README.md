# backend/app/ml - the local ML layer (no external API)

All parameters are `ml_*` fields in `backend/app/config.py` (env `ML_*`, e.g. `ML_EVIDENCE_TOP_K=5`, then restart).
`settings.py` lets this code write `get_ml_settings().chunk_words` for `ml_chunk_words`. The `/evals` page lists the
values the running server uses; most defaults are calibrated by `evals/run_evals.py` (`evals/results/*.json`).

## Modules

- `encoder.py` - `get_encoder()`: BAAI/bge-small-en-v1.5 via fastembed (ONNX, CPU), 384 dims, L2-normalised (cosine = dot product). `ML_ENCODER=hash` is a no-model test encoder.
- `store.py` - embeddings saved per item in the `embedding` table, recomputed when the text or model changes; `cosine_top_k` is exact numpy search.
- `text.py` - `tokenize()` (lowercase, stopwords out, light stemming). `bm25.py` - `BM25`, `normalise()` (divide by the best score).
- `chunking.py` - `chunk_text()`. `evidence.py` - `index_submission()`, `search()`: hybrid passages for the reviewer's `find_evidence` tool.
- `rerank.py` - `rank()`: dataset and paper fit scores. `novelty.py` - `project_novelty()`. `similar.py` - `similar_pairs()`, `similar_to()`.
- `prior.py` - `classify()`: checklist pre-classifier (likely_met / unclear / likely_missing), no LLM.
- `service.py` - item texts (`project_text` = title + idea + current scope's problem statement and objectives), `rescore_project`, `score_breakdowns`.
- `refresh.py`, `runner.py` (`run_ml` thread pool), `warmup.py`, `hooks.py`, `models.py` (`Embedding`, `MLScore`), `schema.py` - plumbing.
- `eval_results/latest.json` - written by `evals/run_evals.py`, served by `GET /api/evals/latest`.

## Formulas and the settings that drive them

| What | Formula | Settings |
|---|---|---|
| BM25 | sum over query words of idf x tf x (k1 + 1) / (tf + k1 x (1 - b + b x len/avglen)); idf = log(1 + (N - n + 0.5) / (n + 0.5)) | `ML_BM25_K1` 1.5, `ML_BM25_B` 0.75 |
| Chunking | windows of `chunk_words` words, each starting `chunk_words - overlap` after the last; shrunk by 10% steps until under `chunk_max_tokens` | `ML_CHUNK_WORDS` 150, `ML_CHUNK_OVERLAP_WORDS` 30, `ML_CHUNK_MAX_TOKENS` 512 |
| Evidence score | w x cosine + (1 - w) x BM25 / max BM25; keep score >= min, first top_k | `ML_EVIDENCE_W_SEMANTIC` 0.70, `ML_EVIDENCE_TOP_K` 3, `ML_EVIDENCE_MIN_SCORE` 0.0, `ML_EVIDENCE_MAX_TOP_K` 8, `ML_EVIDENCE_MAX_CHUNK_CHARS` 2400 |
| Reranker | (w_sem x semantic + w_lex x BM25norm + w_prior x prior) / (sum of weights); semantic = cosine rescaled from [floor, ceil] to [0, 1] | `ML_W_SEMANTIC` 0.70, `ML_W_LEXICAL` 0.20, `ML_W_PRIOR` 0.10, `ML_SIM_FLOOR` 0.40, `ML_SIM_CEIL` 0.85 |
| Reranker prior | mean of known parts: popularity = min(log1p(x) / log1p(scale), 1); datasets add link ok and licence openness; papers add recency = 1 - age/years; 0.5 if nothing known | `ML_DOWNLOADS_SCALE` 1000000, `ML_CITATIONS_SCALE` 10000, `ML_RECENCY_YEARS` 15 |
| Novelty | closeness = (max sim + mean of top-k sims) / 2 over saved papers; score = 100 x (1 - closeness); Low if closeness >= low_at, High if < high_below, else Medium | `ML_NOVELTY_TOP_K` 3, `ML_NOVELTY_LOW_AT` 0.825, `ML_NOVELTY_HIGH_BELOW` 0.74 |
| Similar projects | cosine between stored project vectors >= threshold, newest N projects only | `ML_SIMILAR_THRESHOLD` 0.78, `ML_SIMILAR_MAX_PROJECTS` 2000 |
| Checklist prior | coverage = share of item keywords found; similarity = best chunk cosine rescaled; signal = coverage, similarity or 0.5/0.5 mean; likely_met if >= met_at, likely_missing if < missing_below | `ML_PRIOR_SIGNAL` coverage, `ML_PRIOR_MET_AT` 0.30, `ML_PRIOR_MISSING_BELOW` 0.16, `ML_PRIOR_IN_CHECKLIST` true |
